"""Tests for blockpack.selector — block selection algorithms."""

import pytest

from blockpack.dag import TransactionDAG
from blockpack.models import MAX_BLOCK_WEIGHT, Transaction
from blockpack.selector import (
    AncestorFeeRateSelector,
    SimpleFeeRateSelector,
)
from blockpack.validator import validate_block


def _tx(txid: str, fee: int = 1000, weight: int = 100,
        parents: tuple[str, ...] = ()) -> Transaction:
    """Helper to create test transactions."""
    return Transaction(txid=txid, fee=fee, weight=weight, parents=parents)


def _assert_valid_block(
    block_txids: list[str],
    dag: TransactionDAG,
    max_weight: int = MAX_BLOCK_WEIGHT,
) -> None:
    """Assert that a block passes all validation checks."""
    is_valid, errors = validate_block(block_txids, dag, max_weight)
    assert is_valid, f"Block validation failed: {errors}"


class TestAncestorFeeRateSelector:
    """Tests for the ancestor fee rate greedy algorithm."""

    def test_empty_mempool(self):
        """Empty mempool produces empty block."""
        dag = TransactionDAG([])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        assert result == []

    def test_single_transaction(self):
        """Single transaction that fits is always selected."""
        dag = TransactionDAG([_tx("A", fee=1000, weight=100)])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        assert result == ["A"]
        _assert_valid_block(result, dag)

    def test_independent_by_fee_rate(self):
        """Independent transactions selected by fee rate (highest first)."""
        dag = TransactionDAG([
            _tx("low", fee=100, weight=100),   # rate=1.0
            _tx("mid", fee=200, weight=100),   # rate=2.0
            _tx("high", fee=500, weight=100),  # rate=5.0
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag, max_weight=250)
        # Should pick high and mid (total weight 200, fits within 250)
        assert "high" in result
        assert "mid" in result
        assert len(result) == 2
        _assert_valid_block(result, dag, max_weight=250)

    def test_respects_weight_limit(self):
        """Selector must not exceed the weight limit."""
        dag = TransactionDAG([
            _tx("big", fee=10000, weight=3_500_000),
            _tx("small", fee=5000, weight=600_000),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        total_weight = sum(
            dag.get_transaction(t).weight for t in result
        )
        assert total_weight <= MAX_BLOCK_WEIGHT
        _assert_valid_block(result, dag)

    def test_parent_child_ordering(self):
        """Parent must appear before child in output."""
        dag = TransactionDAG([
            _tx("parent", fee=1000, weight=100),
            _tx("child", fee=2000, weight=100, parents=("parent",)),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        assert result.index("parent") < result.index("child")
        _assert_valid_block(result, dag)

    def test_cpfp_includes_low_fee_parent(self):
        """High-fee child should pull in its low-fee parent (CPFP).

        This is the key advantage of ancestor fee rate over simple
        fee rate selection. The child's high fee makes the parent
        worthwhile to include as a package.
        """
        dag = TransactionDAG([
            _tx("low_parent", fee=100, weight=200),    # rate=0.5
            _tx("high_child", fee=5000, weight=200, parents=("low_parent",)),  # rate=25.0
            # Package rate: (100+5000)/(200+200) = 12.75
            _tx("medium", fee=800, weight=200),        # rate=4.0
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag, max_weight=500)
        # Package (low_parent + high_child) has rate 12.75 > medium's 4.0
        # but weight is 400, and medium is 200, total would be 600 > 500
        # So selector should pick the package (weight 400) over medium (200)
        assert "low_parent" in result
        assert "high_child" in result
        _assert_valid_block(result, dag, max_weight=500)

    def test_diamond_dependency(self):
        """All ancestors included for diamond dependency D."""
        dag = TransactionDAG([
            _tx("A", fee=100, weight=50),
            _tx("B", fee=200, weight=50, parents=("A",)),
            _tx("C", fee=150, weight=50, parents=("A",)),
            _tx("D", fee=1000, weight=50, parents=("B", "C")),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        # D requires A, B, C — all should be included
        assert set(result) >= {"A", "B", "C", "D"}
        # Valid ordering
        assert result.index("A") < result.index("B")
        assert result.index("A") < result.index("C")
        assert result.index("B") < result.index("D")
        assert result.index("C") < result.index("D")
        _assert_valid_block(result, dag)

    def test_near_limit_weight_packing(self):
        """Selector should not exceed the weight limit even with
        transactions that nearly fill the block."""
        dag = TransactionDAG([
            _tx("big", fee=10000, weight=3_900_000),
            _tx("tiny", fee=500, weight=90_000),
            _tx("overflow", fee=20000, weight=200_000),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        total = sum(dag.get_transaction(t).weight for t in result)
        assert total <= MAX_BLOCK_WEIGHT
        _assert_valid_block(result, dag)

    def test_large_tx_fills_block(self):
        """A single large transaction should be selected if it
        has the best fee rate and fits."""
        dag = TransactionDAG([
            _tx("fills_block", fee=100000, weight=3_900_000),
            _tx("leftover", fee=500, weight=90_000),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        total = sum(dag.get_transaction(t).weight for t in result)
        assert total <= MAX_BLOCK_WEIGHT
        assert "fills_block" in result
        assert "leftover" in result  # 3.9M + 90K = 3.99M < 4M
        _assert_valid_block(result, dag)

    def test_all_transactions_fit(self):
        """When all transactions fit, all should be selected."""
        dag = TransactionDAG([
            _tx("A", weight=100),
            _tx("B", weight=100),
            _tx("C", weight=100),
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag)
        assert set(result) == {"A", "B", "C"}

    def test_chain_cpfp(self):
        """Three-level chain with CPFP at the end.

        Chain: p1 (low fee) → p2 (low fee) → p3 (very high fee)
        The ancestor package of p3 should have high enough fee rate
        to justify including the entire chain.
        """
        dag = TransactionDAG([
            _tx("p1", fee=100, weight=100),
            _tx("p2", fee=100, weight=100, parents=("p1",)),
            _tx("p3", fee=5000, weight=100, parents=("p2",)),
            # Individual rate of p1/p2 = 1.0
            # Package rate of p3 = (100+100+5000)/(100+100+100) = 17.33
            _tx("standalone", fee=500, weight=200),  # rate=2.5
        ])
        selector = AncestorFeeRateSelector()
        result = selector.select(dag, max_weight=400)
        # Chain package (weight 300) has rate 17.33, standalone (200) has 2.5
        # Chain should win within 400 WU budget
        assert "p1" in result
        assert "p2" in result
        assert "p3" in result
        _assert_valid_block(result, dag, max_weight=400)


class TestSimpleFeeRateSelector:
    """Tests for the simple fee rate baseline selector."""

    def test_empty_mempool(self):
        """Empty mempool returns empty block."""
        dag = TransactionDAG([])
        selector = SimpleFeeRateSelector()
        result = selector.select(dag)
        assert result == []

    def test_independent_by_fee_rate(self):
        """Selects by individual fee rate, highest first."""
        dag = TransactionDAG([
            _tx("low", fee=100, weight=100),
            _tx("high", fee=500, weight=100),
        ])
        selector = SimpleFeeRateSelector()
        result = selector.select(dag)
        assert result[0] == "high"
        _assert_valid_block(result, dag)

    def test_respects_dependencies(self):
        """Child without selected parent is deferred."""
        dag = TransactionDAG([
            _tx("parent", fee=100, weight=100),
            _tx("child", fee=5000, weight=100, parents=("parent",)),
        ])
        selector = SimpleFeeRateSelector()
        result = selector.select(dag)
        assert result.index("parent") < result.index("child")
        _assert_valid_block(result, dag)

    def test_respects_weight_limit(self):
        """Does not exceed weight limit."""
        dag = TransactionDAG([
            _tx("A", weight=3_000_000),
            _tx("B", weight=1_500_000),
        ])
        selector = SimpleFeeRateSelector()
        result = selector.select(dag)
        total = sum(dag.get_transaction(t).weight for t in result)
        assert total <= MAX_BLOCK_WEIGHT

    def test_multi_pass_unlocking(self):
        """Multi-pass approach discovers transactions whose parents
        become available in subsequent passes."""
        dag = TransactionDAG([
            _tx("grandparent", fee=100, weight=100),
            _tx("parent", fee=100, weight=100, parents=("grandparent",)),
            _tx("child", fee=100, weight=100, parents=("parent",)),
        ])
        selector = SimpleFeeRateSelector()
        result = selector.select(dag)
        assert len(result) == 3
        _assert_valid_block(result, dag)


class TestStrategyComparison:
    """Compare ancestor vs. simple selector on scenarios where
    ancestor fee rate should outperform."""

    def test_ancestor_captures_more_fees(self):
        """Ancestor selector should capture more total fees when
        CPFP dynamics are present."""
        txs = [
            # Low-fee parent with high-fee child (CPFP)
            _tx("low_p", fee=50, weight=500),
            _tx("high_c", fee=5000, weight=500, parents=("low_p",)),
            # Medium standalone transactions
            _tx("med1", fee=400, weight=500),
            _tx("med2", fee=300, weight=500),
            _tx("med3", fee=200, weight=500),
        ]
        dag = TransactionDAG(txs)

        ancestor_sel = AncestorFeeRateSelector()
        simple_sel = SimpleFeeRateSelector()

        ancestor_result = ancestor_sel.select(dag, max_weight=1500)
        simple_result = simple_sel.select(dag, max_weight=1500)

        ancestor_fees = sum(
            dag.get_transaction(t).fee for t in ancestor_result
        )
        simple_fees = sum(
            dag.get_transaction(t).fee for t in simple_result
        )

        # Ancestor should be >= simple (it captures the CPFP package)
        assert ancestor_fees >= simple_fees

        # Both must produce valid blocks
        _assert_valid_block(ancestor_result, dag, max_weight=1500)
        _assert_valid_block(simple_result, dag, max_weight=1500)
