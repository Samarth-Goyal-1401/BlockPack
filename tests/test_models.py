"""Tests for blockpack.models — Transaction and BlockSummary."""

import pytest

from blockpack.models import MAX_BLOCK_WEIGHT, BlockSummary, Transaction


class TestTransaction:
    """Unit tests for the Transaction dataclass."""

    def test_basic_creation(self):
        """Transaction with all fields specified."""
        tx = Transaction(
            txid="abc123", fee=5000, weight=200, parents=("parent1",)
        )
        assert tx.txid == "abc123"
        assert tx.fee == 5000
        assert tx.weight == 200
        assert tx.parents == ("parent1",)

    def test_no_parents_default(self):
        """Transaction with no parents defaults to empty tuple."""
        tx = Transaction(txid="tx1", fee=1000, weight=100)
        assert tx.parents == ()

    def test_fee_rate_calculation(self):
        """fee_rate = fee / weight."""
        tx = Transaction(txid="tx1", fee=1000, weight=250)
        assert tx.fee_rate == pytest.approx(4.0)

    def test_fee_rate_fractional(self):
        """Fee rate with non-integer result."""
        tx = Transaction(txid="tx1", fee=1000, weight=300)
        assert tx.fee_rate == pytest.approx(1000 / 300)

    def test_fee_rate_zero_weight(self):
        """Zero weight should return 0.0 fee rate, not raise."""
        tx = Transaction(txid="tx1", fee=1000, weight=0)
        assert tx.fee_rate == 0.0

    def test_fee_rate_zero_fee(self):
        """Zero-fee transaction has 0.0 fee rate."""
        tx = Transaction(txid="tx1", fee=0, weight=500)
        assert tx.fee_rate == 0.0

    def test_immutability(self):
        """Frozen dataclass should reject attribute assignment."""
        tx = Transaction(txid="tx1", fee=1000, weight=200)
        with pytest.raises(AttributeError):
            tx.fee = 2000  # type: ignore[misc]

    def test_repr_includes_fee_rate(self):
        """repr should include computed fee_rate."""
        tx = Transaction(txid="tx1", fee=1000, weight=250)
        r = repr(tx)
        assert "fee_rate=" in r
        assert "tx1" in r

    def test_multiple_parents(self):
        """Transaction with multiple parent dependencies."""
        tx = Transaction(
            txid="child",
            fee=5000,
            weight=300,
            parents=("parent1", "parent2", "parent3"),
        )
        assert len(tx.parents) == 3


class TestBlockSummary:
    """Unit tests for the BlockSummary dataclass."""

    def test_remaining_weight(self):
        """remaining_weight = MAX_BLOCK_WEIGHT - total_weight."""
        summary = BlockSummary(
            total_transactions=10,
            total_weight=3_000_000,
            total_fee=100_000,
            utilization_pct=75.0,
            avg_fee_rate=0.0333,
            min_fee_rate=0.01,
            max_fee_rate=0.10,
        )
        assert summary.remaining_weight == MAX_BLOCK_WEIGHT - 3_000_000

    def test_full_block(self):
        """A fully-utilized block has 0 remaining weight."""
        summary = BlockSummary(
            total_transactions=100,
            total_weight=MAX_BLOCK_WEIGHT,
            total_fee=500_000,
            utilization_pct=100.0,
            avg_fee_rate=0.125,
            min_fee_rate=0.01,
            max_fee_rate=1.0,
        )
        assert summary.remaining_weight == 0


class TestConstants:
    """Verify Bitcoin consensus constants."""

    def test_max_block_weight(self):
        """BIP 141 defines max block weight as 4,000,000 WU."""
        assert MAX_BLOCK_WEIGHT == 4_000_000
