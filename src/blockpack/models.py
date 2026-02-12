"""
Transaction and block data models for BlockPack.

Design Decision: We use a frozen dataclass for Transaction to ensure
immutability after parsing. This prevents accidental mutation during DAG
traversal and block selection — mirroring Bitcoin Core's approach where
CTransaction objects are immutable once deserialized.

The fee_rate property (fee/weight in sat/WU) is the primary metric for
transaction prioritization, consistent with Bitcoin Core's mining algorithm.
"""

from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Consensus Constants
# ---------------------------------------------------------------------------

# Maximum block weight in weight units (WU), defined in BIP 141.
# 1 non-witness byte = 4 WU, 1 witness byte = 1 WU.
# This replaced the legacy 1 MB block size limit after SegWit activation.
MAX_BLOCK_WEIGHT: int = 4_000_000


# ---------------------------------------------------------------------------
# Transaction Model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Transaction:
    """A mempool transaction with fee, weight, and dependency information.

    In Bitcoin, each transaction occupies block space (measured in weight
    units) and pays a fee to the miner. Transactions may depend on
    unconfirmed parent transactions — spending outputs that haven't been
    included in a block yet. A valid block must include parents before
    their children.

    Attributes:
        txid: Transaction identifier. In real Bitcoin, this is a 64-char
              hex string (double SHA-256 hash). Simplified here for clarity.
        fee: Transaction fee in satoshis. Miners collect this as revenue.
        weight: Transaction weight in weight units (WU). Determines how
                much block space this transaction consumes.
        parents: Tuple of parent transaction IDs. These transactions must
                 appear earlier in the block. An empty tuple means this
                 transaction has no unconfirmed dependencies.
    """

    txid: str
    fee: int
    weight: int
    parents: tuple[str, ...] = field(default_factory=tuple)

    @property
    def fee_rate(self) -> float:
        """Fee rate in satoshis per weight unit (sat/WU).

        This is the standard metric for transaction prioritization.
        Higher fee rate = higher priority for block inclusion.

        Note: Bitcoin Core uses sat/vB (virtual byte) where 1 vB = 4 WU.
        We use sat/WU here for direct weight-based comparison. To convert:
            fee_rate_sat_per_vb = fee_rate_sat_per_wu * 4
        """
        if self.weight <= 0:
            return 0.0
        return self.fee / self.weight

    def __repr__(self) -> str:
        return (
            f"Transaction(txid={self.txid!r}, fee={self.fee}, "
            f"weight={self.weight}, fee_rate={self.fee_rate:.4f}, "
            f"parents={self.parents})"
        )


# ---------------------------------------------------------------------------
# Block Summary
# ---------------------------------------------------------------------------


@dataclass
class BlockSummary:
    """Summary statistics for an assembled block.

    Captures key metrics that miners and pool operators use to evaluate
    block template quality: total revenue, space utilization, and fee
    rate distribution.
    """

    total_transactions: int
    total_weight: int
    total_fee: int
    utilization_pct: float
    avg_fee_rate: float
    min_fee_rate: float
    max_fee_rate: float

    @property
    def remaining_weight(self) -> int:
        """Unused block weight capacity in WU."""
        return MAX_BLOCK_WEIGHT - self.total_weight
