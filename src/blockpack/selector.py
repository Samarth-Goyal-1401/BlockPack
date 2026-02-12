"""
Block selection algorithms for fee-optimal transaction packing.

Problem:
    Given a set of mempool transactions with fees, weights, and
    dependency relationships, select an ordered subset that:
    1. Maximizes total fees collected (miner revenue)
    2. Respects the block weight limit (4,000,000 WU)
    3. Maintains valid dependency ordering (parents before children)

This is a variant of the 0/1 Knapsack Problem with precedence
constraints — NP-hard in general. We implement practical heuristics.

Strategies Implemented:
    1. AncestorFeeRateSelector — mirrors Bitcoin Core's BlockAssembler
       (src/node/miner.cpp::addPackageTxs). Evaluates transactions by
       the fee rate of their entire ancestor package.
    2. SimpleFeeRateSelector — baseline that selects by individual
       fee rate, ignoring package economics. Useful for benchmarking.

Extension Points (for future work):
    - Branch-and-Bound solver for provably optimal results on small inputs
    - Descendant-aware scoring for better CPFP capture
    - Fee-bumping simulation (RBF-aware selection)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque

from .dag import TransactionDAG
from .models import MAX_BLOCK_WEIGHT


class SelectionStrategy(ABC):
    """Abstract base class for block selection strategies.

    Implement this interface to add new selection algorithms.
    Each strategy must return a list of txids in valid dependency
    order (parents before children) that fits within the weight limit.
    """

    @abstractmethod
    def select(
        self,
        dag: TransactionDAG,
        max_weight: int = MAX_BLOCK_WEIGHT,
    ) -> list[str]:
        """Select transactions for block inclusion.

        Args:
            dag: Transaction dependency graph.
            max_weight: Maximum block weight in weight units.

        Returns:
            Ordered list of txids (parents before children, total
            weight ≤ max_weight).
        """
        ...


# ======================================================================
# Ancestor Fee Rate Selector (Bitcoin Core's approach)
# ======================================================================


class AncestorFeeRateSelector(SelectionStrategy):
    """Greedy selector based on ancestor fee rate using a Priority Queue.

    Algorithm:
        1. Preprocessing:
           - Calculate initial "ancestor package" for every transaction.
           - Push (-fee_rate, txid, weight, fee) to a Min-Heap.
        2. Selection Loop:
           - Pop best candidate.
           - Skip if already selected.
           - Lazy Update: Check if any ancestors were already selected.
             If so, re-calculate the *current* package (unselected ancestors only).
             If the new score is worse, push back to heap and skip.
           - Weight Check: If package fits in remaining space, add it.
             If not, skip (but continue loop to find smaller packages).

    Complexity:
        Time:  O(N log N) for heap operations + O(N * AvgDepth) for updates.
               With caching, amortized cost is low.
        Space: O(N) for heap and cache.
    """

    def select(
        self,
        dag: TransactionDAG,
        max_weight: int = MAX_BLOCK_WEIGHT,
    ) -> list[str]:
        import heapq
        from functools import lru_cache

        selected_order: list[str] = []
        selected_set: set[str] = set()
        current_weight = 0

        # --- 1. Caching Helpers ---

        # We use a closure or instance method to wrap the DAG queries with caching.
        # Since TransactionDAG is mutable in theory (though we treat it as immutable),
        # lru_cache on self methods is safer if the DAG doesn't change during selection.
        # For this specific execution, the DAG is static.

        @lru_cache(maxsize=None)
        def get_all_ancestors_cached(txid: str) -> frozenset[str]:
            """Cached recursive ancestor lookup."""
            ancestors = set()
            # Use the DAG's direct parent lookup, which is fast
            for parent in dag.get_parents(txid):
                ancestors.add(parent)
                ancestors.update(get_all_ancestors_cached(parent))
            return frozenset(ancestors)

        def get_package_metrics(txid: str, current_selected: set[str]) -> tuple[float, int, int]:
            """Calculate (fee_rate, weight, fee) for the *unselected* ancestor package."""
            all_ancestors = get_all_ancestors_cached(txid)
            
            # Filter for unselected
            package_txids = [a for a in all_ancestors if a not in current_selected]
            package_txids.append(txid) # Always include self

            pkg_fee = 0
            pkg_weight = 0
            
            for t in package_txids:
                tx = dag.get_transaction(t)
                if tx:
                    pkg_fee += tx.fee
                    pkg_weight += tx.weight
            
            if pkg_weight == 0:
                return 0.0, 0, 0
            
            return pkg_fee / pkg_weight, pkg_weight, pkg_fee

        # --- 2. Preprocessing & Heap Initialization ---
        
        # Heap stores: (-fee_rate, txid, cached_weight, cached_fee)
        # We invert fee_rate for Max-Heap behavior using Python's Min-Heap
        candidate_heap = []

        all_txids = [tx.txid for tx in dag.transactions]
        
        for txid in all_txids:
            # Initial calculation assumes nothing is selected yet
            rate, weight, fee = get_package_metrics(txid, set())
            if weight > 0:
                heapq.heappush(candidate_heap, (-rate, txid, weight, fee))

        # --- 3. Selection Loop ---

        while candidate_heap and current_weight < max_weight:
            neg_rate, txid, cached_weight, cached_fee = heapq.heappop(candidate_heap)
            
            # 3a. Validity Check
            if txid in selected_set:
                continue

            # 3b. Lazy Update / Stale Score Check
            # We need to see if the "cached" metrics match reality.
            # Reality changes if any ancestor was selected since we pushed this.
            
            # Quick check: are any ancestors in selected_set?
            # If get_all_ancestors_cached(txid) has overlap with selected_set, 
            # we *might* need to update.
            # However, simpler is to just re-calculate. With caching, it's fast.
            # Only strictly necessary if we want perfect greedy behavior.
            
            # Optimization: Check if the 'cached_weight' is consistent with 
            # 'current_unselected_weight'. If not, we MUST re-evaluate.
            
            current_rate, current_pkg_weight, current_pkg_fee = get_package_metrics(txid, selected_set)
            
            # Floating point comparison tolerance could be added, but != is strictly safer for mechanics
            # If the calculated weight is different, it means some ancestors were selected.
            # OR if the score significantly changed.
            
            # In "Lazy Update", if the new score is WORSE (lower rate -> higher neg_rate),
            # we push it back and process the next best.
            # Note: -current_rate > neg_rate means current_rate < old_rate (worse).
            
            # We treat the heap metric as a "promise". If the promise doesn't hold,
            # we re-queue with the truth.
            if current_pkg_weight != cached_weight:
                # The package has changed (shrunk).
                # Push back with new metrics.
                heapq.heappush(candidate_heap, (-current_rate, txid, current_pkg_weight, current_pkg_fee))
                continue

            # 3c. Feasibility Check (Weight Limit)
            if current_weight + current_pkg_weight > max_weight:
                # Too big to fit. Discard this package, but continue loop 
                # to see if smaller packages fit.
                continue

            # 3d. Commit
            # Add unselected ancestors + self in topological order
            
            # Get unselected ancestors again (fast with cache/filter)
            all_anc = get_all_ancestors_cached(txid)
            unselected_anc = [a for a in all_anc if a not in selected_set]
            
            # Sort them topologically?
            # Actually, we can just defer to a topo-sorter, OR
            # simpler: just add them. But we need strict order in the output.
            # The 'SimpleFeeRateSelector' added them.
            # We need a helper to strict-topo-sort the *current package patch*.
            
            package_to_add = unselected_anc + [txid]
            
            # Topological sort of just this package subset
            # Filter dag to just these nodes?
            # Faster: Standard topo sort on subset.
            
            sorted_package = self._topological_sort_subset(package_to_add, dag)
            
            for p_txid in sorted_package:
                if p_txid not in selected_set: # Should be all of them, but safety first
                    selected_order.append(p_txid)
                    selected_set.add(p_txid)
                    current_weight += dag.get_transaction(p_txid).weight # type: ignore

        # --- 4. Dust Filler (Last Mile Optimization) ---
        # Try to fill remaining space with small, dependency-free transactions
        if current_weight < max_weight:
            self._fill_dust(
                dag, selected_set, selected_order, current_weight, max_weight
            )

        return selected_order

    def _fill_dust(
        self,
        dag: TransactionDAG,
        selected_set: set[str],
        selected_order: list[str],
        current_weight: int,
        max_weight: int,
    ) -> None:
        """Fill remaining block space with small independent transactions."""
        # Find all unselected transactions whose parents are ALL selected
        candidates = []
        for tx in dag.transactions:
            if tx.txid in selected_set:
                continue
            
            # Check if all parents are selected
            parents = dag.get_parents(tx.txid)
            if all(p in selected_set for p in parents):
                candidates.append(tx)
        
        # Sort by individual fee rate (descending)
        candidates.sort(key=lambda t: t.fee_rate, reverse=True)
        
        for tx in candidates:
            if current_weight + tx.weight <= max_weight:
                selected_order.append(tx.txid)
                selected_set.add(tx.txid)
                current_weight += tx.weight
                
                # If we filled it exactly, break
                if current_weight == max_weight:
                    break

    def _topological_sort_subset(self, subset_txids: list[str], dag: TransactionDAG) -> list[str]:
        """Topologically sort a subset of transactions."""
        # This is a mini-Kahn's on the subgraph induced by subset_txids
        subset_set = set(subset_txids)
        in_degree = {t: 0 for t in subset_txids}
        
        # Calculate in-degree relative to the subset
        for t in subset_txids:
            for parent in dag.get_parents(t):
                if parent in subset_set:
                    in_degree[t] += 1
        
        queue = deque([t for t in subset_txids if in_degree[t] == 0])
        result = []
        
        while queue:
            node = queue.popleft()
            result.append(node)
            
            # We don't have a cheap 'get_children_in_subset', so we iterate children
            for child in dag.get_children(node):
                if child in subset_set:
                    in_degree[child] -= 1
                    if in_degree[child] == 0:
                        queue.append(child)
        
        return result


# ======================================================================
# Simple Fee Rate Selector (Baseline)
# ======================================================================


class SimpleFeeRateSelector(SelectionStrategy):
    """Baseline selector using individual fee rate.

    Selects transactions strictly by individual fee rate (descending),
    only including transactions whose parents are already selected.
    Does NOT consider package economics (ancestor fee rate).

    This is intentionally suboptimal — it serves as a benchmark to
    demonstrate the revenue improvement from ancestor-aware selection.

    A transaction with a very high fee rate but a low-fee parent will
    be deferred until the parent is independently selected, potentially
    leaving revenue on the table.
    """

    def select(
        self,
        dag: TransactionDAG,
        max_weight: int = MAX_BLOCK_WEIGHT,
    ) -> list[str]:
        selected_order: list[str] = []
        selected_set: set[str] = set()
        current_weight = 0

        # Sort all transactions by individual fee rate (descending)
        sorted_txs = sorted(
            dag.transactions,
            key=lambda tx: tx.fee_rate,
            reverse=True,
        )

        # Multiple passes — each pass may unlock new transactions
        # whose parents were selected in a previous pass.
        changed = True
        while changed:
            changed = False
            for tx in sorted_txs:
                if tx.txid in selected_set:
                    continue
                if current_weight + tx.weight > max_weight:
                    continue

                # Only select if all in-mempool parents are selected
                parents = dag.get_parents(tx.txid)
                if all(p in selected_set for p in parents):
                    selected_order.append(tx.txid)
                    selected_set.add(tx.txid)
                    current_weight += tx.weight
                    changed = True

        return selected_order
