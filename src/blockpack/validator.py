"""
Block and transaction validation.

Validates assembled blocks against Bitcoin consensus rules relevant
to transaction selection:

1. Block weight limit (4,000,000 WU per BIP 141)
2. Dependency ordering (parents must appear before children)
3. No duplicate transactions
4. All referenced transactions must exist in the mempool

Design Decision: Validation is a separate module from selection to
maintain single-responsibility principle. This enables:
- Validating blocks produced by ANY strategy (not just ours)
- Reuse in unit tests for verifying strategy correctness
- Independent evolution of validation rules vs. selection logic
"""

from __future__ import annotations

from .models import MAX_BLOCK_WEIGHT, BlockSummary, Transaction
from .dag import TransactionDAG


class ValidationError(Exception):
    """Raised when a block fails consensus validation."""


def validate_block(
    block_txids: list[str],
    dag: TransactionDAG,
    max_weight: int = MAX_BLOCK_WEIGHT,
) -> tuple[bool, list[str]]:
    """Validate a proposed block against consensus rules.

    Checks performed (in order):
        1. All txids reference known transactions in the DAG.
        2. No duplicate txids.
        3. Parent dependencies are satisfied (parents appear earlier).
        4. Total block weight does not exceed max_weight.

    Args:
        block_txids: Ordered list of transaction IDs in the proposed block.
        dag: Transaction dependency graph containing the transactions.
        max_weight: Maximum allowed block weight in weight units.

    Returns:
        Tuple of (is_valid, error_messages).
        is_valid is True if all checks pass. error_messages is empty
        when is_valid is True, otherwise contains human-readable
        descriptions of each violation found.
    """
    errors: list[str] = []
    seen: set[str] = set()
    total_weight = 0

    for i, txid in enumerate(block_txids):
        # Check existence
        tx = dag.get_transaction(txid)
        if tx is None:
            errors.append(f"Position {i}: Unknown transaction '{txid}'")
            continue

        # Check duplicates
        if txid in seen:
            errors.append(f"Position {i}: Duplicate transaction '{txid}'")
            continue

        # Check dependency ordering
        for parent_id in dag.get_parents(txid):
            if parent_id not in seen:
                errors.append(
                    f"Position {i}: Transaction '{txid}' appears before "
                    f"its parent '{parent_id}'"
                )

        seen.add(txid)
        total_weight += tx.weight

    # Check weight limit
    if total_weight > max_weight:
        errors.append(
            f"Block weight {total_weight:,} exceeds limit "
            f"{max_weight:,} (over by {total_weight - max_weight:,} WU)"
        )

    return len(errors) == 0, errors


def compute_block_summary(
    block_txids: list[str],
    dag: TransactionDAG,
) -> BlockSummary:
    """Compute summary statistics for an assembled block.

    Provides key metrics for evaluating block template quality:
    total revenue, space utilization, and fee rate distribution.

    Args:
        block_txids: Ordered list of transaction IDs in the block.
        dag: Transaction dependency graph.

    Returns:
        BlockSummary with aggregate statistics.
    """
    if not block_txids:
        return BlockSummary(
            total_transactions=0,
            total_weight=0,
            total_fee=0,
            utilization_pct=0.0,
            avg_fee_rate=0.0,
            min_fee_rate=0.0,
            max_fee_rate=0.0,
        )

    transactions: list[Transaction] = []
    for txid in block_txids:
        tx = dag.get_transaction(txid)
        if tx is not None:
            transactions.append(tx)

    total_weight = sum(tx.weight for tx in transactions)
    total_fee = sum(tx.fee for tx in transactions)
    fee_rates = [tx.fee_rate for tx in transactions]

    return BlockSummary(
        total_transactions=len(transactions),
        total_weight=total_weight,
        total_fee=total_fee,
        utilization_pct=(total_weight / MAX_BLOCK_WEIGHT) * 100,
        avg_fee_rate=total_fee / total_weight if total_weight > 0 else 0.0,
        min_fee_rate=min(fee_rates),
        max_fee_rate=max(fee_rates),
    )
