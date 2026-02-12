"""
Transaction Dependency DAG (Directed Acyclic Graph) builder.

Constructs and validates a dependency graph from parsed transactions.
In Bitcoin's mempool, transactions can spend outputs created by other
unconfirmed transactions. A valid block must include parent transactions
before their children — this ordering constraint is captured by the DAG.

Design Decision: We use adjacency lists for both parent→child and
child→parent edges. This enables O(1) amortized neighbor lookup and
efficient traversal in both directions, which the ancestor fee rate
algorithm requires. The space overhead is acceptable for typical mempool
sizes (10K–100K transactions).

Cycle Detection: Uses Kahn's algorithm (BFS-based topological sort).
Cycles are impossible in Bitcoin's UTXO model (you cannot spend an
output that depends on spending itself), but malformed input data could
contain them. We detect and report cycles as validation errors.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Optional

from .models import Transaction


class DAGError(Exception):
    """Raised when the transaction dependency graph is invalid."""


class TransactionDAG:
    """Directed Acyclic Graph of mempool transaction dependencies.

    Nodes are transactions. A directed edge from A → B means
    "A is a parent of B" (B spends an output of A). Including B
    in a block requires including A first.

    This models Bitcoin's UTXO dependency chain within the mempool.
    """

    def __init__(self, transactions: list[Transaction]) -> None:
        """Build a DAG from a list of transactions.

        Missing parents (referenced but not in the transaction list) are
        silently skipped — they are assumed to already be confirmed
        on-chain. This is consistent with real mempool behavior, where
        a transaction spending a confirmed output has no in-mempool parent.

        Args:
            transactions: List of transactions with parent references.
        """
        self._tx_map: dict[str, Transaction] = {}
        self._children: dict[str, list[str]] = defaultdict(list)
        self._parents: dict[str, list[str]] = defaultdict(list)
        self._roots: list[str] = []

        self._build(transactions)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _build(self, transactions: list[Transaction]) -> None:
        """Construct the DAG from a transaction list."""
        # Index all transactions by txid
        for tx in transactions:
            self._tx_map[tx.txid] = tx

        # Build adjacency lists (only for parents present in the mempool)
        for tx in transactions:
            resolved_parents: list[str] = []
            for parent_id in tx.parents:
                if parent_id not in self._tx_map:
                    # Parent is already confirmed on-chain — skip.
                    continue
                self._children[parent_id].append(tx.txid)
                resolved_parents.append(parent_id)
            self._parents[tx.txid] = resolved_parents

        # Root transactions have no in-mempool parents
        self._roots = [
            txid for txid in self._tx_map if not self._parents[txid]
        ]

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_transaction(self, txid: str) -> Optional[Transaction]:
        """Look up a transaction by ID. Returns None if not found."""
        return self._tx_map.get(txid)

    def get_children(self, txid: str) -> list[str]:
        """Get direct child txids (transactions that spend this tx's outputs)."""
        return list(self._children.get(txid, []))

    def get_parents(self, txid: str) -> list[str]:
        """Get direct in-mempool parent txids."""
        return list(self._parents.get(txid, []))

    def get_ancestors(self, txid: str) -> set[str]:
        """Get all ancestors of a transaction (transitive closure of parents).

        The ancestor set is central to the ancestor fee rate algorithm.
        Bitcoin Core tracks this for every mempool entry to enable
        efficient block template generation.

        Returns:
            Set of txids of all ancestors (does NOT include txid itself).
        """
        ancestors: set[str] = set()
        queue = deque(self._parents.get(txid, []))

        while queue:
            parent = queue.popleft()
            if parent not in ancestors:
                ancestors.add(parent)
                queue.extend(self._parents.get(parent, []))

        return ancestors

    def get_descendants(self, txid: str) -> set[str]:
        """Get all descendants of a transaction (transitive children).

        Returns:
            Set of txids of all descendants (does NOT include txid itself).
        """
        descendants: set[str] = set()
        queue = deque(self._children.get(txid, []))

        while queue:
            child = queue.popleft()
            if child not in descendants:
                descendants.add(child)
                queue.extend(self._children.get(child, []))

        return descendants

    # ------------------------------------------------------------------
    # Structural Analysis
    # ------------------------------------------------------------------

    def has_cycles(self) -> bool:
        """Detect cycles using Kahn's algorithm.

        A valid UTXO dependency graph is always acyclic — cycles indicate
        malformed input data. We perform this check before block selection
        to provide clear error reporting.

        Returns:
            True if the graph contains at least one cycle.
        """
        in_degree = {
            txid: len(self._parents.get(txid, []))
            for txid in self._tx_map
        }
        queue = deque(
            txid for txid, deg in in_degree.items() if deg == 0
        )
        visited_count = 0

        while queue:
            node = queue.popleft()
            visited_count += 1
            for child in self._children.get(node, []):
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    queue.append(child)

        return visited_count != len(self._tx_map)

    def topological_order(self) -> list[str]:
        """Return txids in topological order (parents before children).

        Uses Kahn's algorithm. Ties are broken by fee rate (descending)
        to produce a deterministic, revenue-friendly ordering.

        This ordering is required for valid Bitcoin blocks — a
        transaction spending an unconfirmed output must appear after
        the transaction that created that output.

        Returns:
            List of txids in valid dependency order.

        Raises:
            DAGError: If the graph contains cycles.
        """
        in_degree = {
            txid: len(self._parents.get(txid, []))
            for txid in self._tx_map
        }
        # Seed with roots, sorted by fee rate descending for determinism
        queue = deque(
            sorted(
                (txid for txid, deg in in_degree.items() if deg == 0),
                key=lambda t: self._tx_map[t].fee_rate,
                reverse=True,
            )
        )
        order: list[str] = []

        while queue:
            node = queue.popleft()
            order.append(node)
            # Release children, sorted by fee rate for determinism
            newly_ready = []
            for child in self._children.get(node, []):
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    newly_ready.append(child)
            newly_ready.sort(
                key=lambda t: self._tx_map[t].fee_rate, reverse=True
            )
            queue.extend(newly_ready)

        if len(order) != len(self._tx_map):
            raise DAGError(
                "Cycle detected in transaction dependency graph. "
                "This indicates invalid mempool data — circular "
                "dependencies are impossible in Bitcoin's UTXO model."
            )

        return order

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def roots(self) -> list[str]:
        """Txids of root transactions (no in-mempool parents)."""
        return list(self._roots)

    @property
    def transactions(self) -> list[Transaction]:
        """All transactions in the DAG."""
        return list(self._tx_map.values())

    @property
    def size(self) -> int:
        """Number of transactions in the DAG."""
        return len(self._tx_map)

    def __repr__(self) -> str:
        return (
            f"TransactionDAG(transactions={self.size}, "
            f"roots={len(self._roots)})"
        )
