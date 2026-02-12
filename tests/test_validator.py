"""Tests for blockpack.validator — block validation and summary stats."""

import pytest

from blockpack.dag import TransactionDAG
from blockpack.models import MAX_BLOCK_WEIGHT, Transaction
from blockpack.validator import compute_block_summary, validate_block


def _tx(txid: str, fee: int = 1000, weight: int = 100,
        parents: tuple[str, ...] = ()) -> Transaction:
    """Helper to create test transactions."""
    return Transaction(txid=txid, fee=fee, weight=weight, parents=parents)


class TestValidateBlock:
    """Tests for the validate_block function."""

    def test_valid_block(self):
        """A correctly ordered block should pass validation."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
        ])
        is_valid, errors = validate_block(["A", "B"], dag)
        assert is_valid is True
        assert errors == []

    def test_valid_single_transaction(self):
        """Block with a single root transaction is valid."""
        dag = TransactionDAG([_tx("A")])
        is_valid, errors = validate_block(["A"], dag)
        assert is_valid is True

    def test_empty_block(self):
        """Empty block is technically valid (no violations)."""
        dag = TransactionDAG([_tx("A")])
        is_valid, errors = validate_block([], dag)
        assert is_valid is True

    def test_dependency_violation(self):
        """Child before parent should fail validation."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
        ])
        is_valid, errors = validate_block(["B", "A"], dag)
        assert is_valid is False
        assert any("before its parent" in e for e in errors)

    def test_unknown_transaction(self):
        """Transaction not in DAG should fail validation."""
        dag = TransactionDAG([_tx("A")])
        is_valid, errors = validate_block(["A", "unknown"], dag)
        assert is_valid is False
        assert any("Unknown transaction" in e for e in errors)

    def test_duplicate_transaction(self):
        """Duplicate txid in block should fail validation."""
        dag = TransactionDAG([_tx("A")])
        is_valid, errors = validate_block(["A", "A"], dag)
        assert is_valid is False
        assert any("Duplicate" in e for e in errors)

    def test_weight_overflow(self):
        """Block exceeding weight limit should fail validation."""
        dag = TransactionDAG([
            _tx("A", weight=3_000_000),
            _tx("B", weight=1_500_000),
        ])
        is_valid, errors = validate_block(
            ["A", "B"], dag, max_weight=MAX_BLOCK_WEIGHT
        )
        assert is_valid is False
        assert any("exceeds limit" in e for e in errors)

    def test_weight_exactly_at_limit(self):
        """Block at exactly the weight limit should pass."""
        dag = TransactionDAG([
            _tx("A", weight=2_000_000),
            _tx("B", weight=2_000_000),
        ])
        is_valid, errors = validate_block(
            ["A", "B"], dag, max_weight=MAX_BLOCK_WEIGHT
        )
        assert is_valid is True

    def test_diamond_valid_order(self):
        """Valid ordering of diamond dependency passes."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        is_valid, errors = validate_block(
            ["A", "B", "C", "D"], dag
        )
        assert is_valid is True

    def test_diamond_invalid_order(self):
        """D before B in diamond should fail."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        is_valid, errors = validate_block(
            ["A", "C", "D", "B"], dag
        )
        assert is_valid is False

    def test_custom_max_weight(self):
        """Custom max_weight should be respected."""
        dag = TransactionDAG([_tx("A", weight=500)])
        is_valid, errors = validate_block(
            ["A"], dag, max_weight=400
        )
        assert is_valid is False

    def test_near_limit_weight(self):
        """Block weight 1 WU over limit should fail."""
        dag = TransactionDAG([
            _tx("A", weight=MAX_BLOCK_WEIGHT),
            _tx("B", weight=1),
        ])
        is_valid, errors = validate_block(["A", "B"], dag)
        assert is_valid is False


class TestComputeBlockSummary:
    """Tests for compute_block_summary."""

    def test_empty_block_summary(self):
        """Empty block should return zeroed summary."""
        dag = TransactionDAG([_tx("A")])
        summary = compute_block_summary([], dag)
        assert summary.total_transactions == 0
        assert summary.total_weight == 0
        assert summary.total_fee == 0
        assert summary.utilization_pct == 0.0

    def test_single_transaction_summary(self):
        """Summary for a single-transaction block."""
        dag = TransactionDAG([_tx("A", fee=5000, weight=200)])
        summary = compute_block_summary(["A"], dag)
        assert summary.total_transactions == 1
        assert summary.total_weight == 200
        assert summary.total_fee == 5000
        assert summary.min_fee_rate == pytest.approx(25.0)
        assert summary.max_fee_rate == pytest.approx(25.0)

    def test_multi_transaction_summary(self):
        """Summary aggregates correctly across transactions."""
        dag = TransactionDAG([
            _tx("A", fee=1000, weight=100),
            _tx("B", fee=2000, weight=200),
        ])
        summary = compute_block_summary(["A", "B"], dag)
        assert summary.total_transactions == 2
        assert summary.total_weight == 300
        assert summary.total_fee == 3000
        assert summary.avg_fee_rate == pytest.approx(10.0)
        assert summary.min_fee_rate == pytest.approx(10.0)
        assert summary.max_fee_rate == pytest.approx(10.0)

    def test_utilization_percentage(self):
        """Utilization should be (weight/MAX_BLOCK_WEIGHT)*100."""
        dag = TransactionDAG([_tx("A", weight=2_000_000)])
        summary = compute_block_summary(["A"], dag)
        assert summary.utilization_pct == pytest.approx(50.0)
