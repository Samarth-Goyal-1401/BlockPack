"""Tests for blockpack.dag — TransactionDAG construction and traversal."""

import pytest

from blockpack.dag import DAGError, TransactionDAG
from blockpack.models import Transaction


def _tx(txid: str, fee: int = 1000, weight: int = 100,
        parents: tuple[str, ...] = ()) -> Transaction:
    """Helper to create test transactions concisely."""
    return Transaction(txid=txid, fee=fee, weight=weight, parents=parents)


class TestDAGConstruction:
    """Tests for DAG building from transaction lists."""

    def test_empty_dag(self):
        """DAG from empty list should have size 0."""
        dag = TransactionDAG([])
        assert dag.size == 0
        assert dag.roots == []
        assert dag.transactions == []

    def test_single_transaction(self):
        """Single transaction with no parents is a root."""
        dag = TransactionDAG([_tx("tx1")])
        assert dag.size == 1
        assert dag.roots == ["tx1"]

    def test_parent_child(self):
        """Basic parent→child relationship."""
        dag = TransactionDAG([
            _tx("parent"),
            _tx("child", parents=("parent",)),
        ])
        assert dag.size == 2
        assert "parent" in dag.roots
        assert "child" not in dag.roots
        assert dag.get_children("parent") == ["child"]
        assert dag.get_parents("child") == ["parent"]

    def test_missing_parent_skipped(self):
        """References to missing parents are silently ignored.

        In a real mempool, missing parents are already confirmed
        on-chain. The transaction is treated as having no
        in-mempool dependencies.
        """
        dag = TransactionDAG([
            _tx("child", parents=("confirmed_parent",)),
        ])
        assert dag.size == 1
        assert dag.roots == ["child"]
        assert dag.get_parents("child") == []

    def test_diamond_dependency(self):
        """Diamond: A→B, A→C, B→D, C→D."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        assert dag.size == 4
        assert dag.roots == ["A"]
        assert set(dag.get_children("A")) == {"B", "C"}
        assert set(dag.get_parents("D")) == {"B", "C"}

    def test_chain_dependency(self):
        """Linear chain: A→B→C."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("B",)),
        ])
        assert dag.roots == ["A"]
        assert dag.get_children("A") == ["B"]
        assert dag.get_children("B") == ["C"]
        assert dag.get_children("C") == []


class TestAncestorsAndDescendants:
    """Tests for ancestor and descendant traversal."""

    def test_no_ancestors(self):
        """Root transaction has no ancestors."""
        dag = TransactionDAG([_tx("root")])
        assert dag.get_ancestors("root") == set()

    def test_direct_ancestor(self):
        """Child's ancestor set includes direct parent."""
        dag = TransactionDAG([
            _tx("parent"),
            _tx("child", parents=("parent",)),
        ])
        assert dag.get_ancestors("child") == {"parent"}

    def test_transitive_ancestors(self):
        """Grandchild's ancestors include parent and grandparent."""
        dag = TransactionDAG([
            _tx("gp"),
            _tx("p", parents=("gp",)),
            _tx("c", parents=("p",)),
        ])
        assert dag.get_ancestors("c") == {"p", "gp"}

    def test_diamond_ancestors(self):
        """D's ancestors in diamond A→B,C→D include A, B, C."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        assert dag.get_ancestors("D") == {"A", "B", "C"}

    def test_descendants(self):
        """A's descendants in chain A→B→C."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("B",)),
        ])
        assert dag.get_descendants("A") == {"B", "C"}

    def test_no_descendants(self):
        """Leaf transaction has no descendants."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
        ])
        assert dag.get_descendants("B") == set()


class TestCycleDetection:
    """Tests for cycle detection in the DAG."""

    def test_no_cycle_in_chain(self):
        """Linear chain has no cycles."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("B",)),
        ])
        assert dag.has_cycles() is False

    def test_no_cycle_in_diamond(self):
        """Diamond dependency is acyclic."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        assert dag.has_cycles() is False

    def test_cycle_detected(self):
        """Mutual dependency creates a cycle.

        This is impossible in real Bitcoin (UTXO model prevents it),
        but malformed input data could contain cycles. We detect them.

        We construct the cycle by manipulating the DAG internals
        since our parser wouldn't allow creating this naturally.
        """
        # Create A→B→C normally, then inject C→A edge
        txs = [
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("B",)),
        ]
        dag = TransactionDAG(txs)
        # Manually inject cycle: C→A
        dag._children["C"].append("A")
        dag._parents["A"].append("C")
        assert dag.has_cycles() is True

    def test_self_referencing_skipped(self):
        """A transaction referencing itself as parent — parent is
        not in mempool (it IS itself), so it's skipped."""
        # When a tx lists itself as parent, the parent lookup
        # will find it in tx_map but this creates a degenerate case.
        # Our DAG builder resolves parents that exist in tx_map.
        dag = TransactionDAG([
            _tx("A", parents=("A",)),
        ])
        # A references itself, but since "A" IS in tx_map, it gets
        # added as its own parent, creating a trivial cycle.
        assert dag.has_cycles() is True


class TestTopologicalOrder:
    """Tests for topological sorting."""

    def test_single_transaction(self):
        """Single transaction topo order is just itself."""
        dag = TransactionDAG([_tx("A")])
        order = dag.topological_order()
        assert order == ["A"]

    def test_chain_order(self):
        """Chain A→B→C must produce [A, B, C]."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("B",)),
        ])
        order = dag.topological_order()
        assert order == ["A", "B", "C"]

    def test_diamond_order(self):
        """Diamond: A must come before B and C, which must come before D."""
        dag = TransactionDAG([
            _tx("A"),
            _tx("B", parents=("A",)),
            _tx("C", parents=("A",)),
            _tx("D", parents=("B", "C")),
        ])
        order = dag.topological_order()
        assert order.index("A") < order.index("B")
        assert order.index("A") < order.index("C")
        assert order.index("B") < order.index("D")
        assert order.index("C") < order.index("D")

    def test_independent_transactions(self):
        """Independent transactions can appear in any order."""
        dag = TransactionDAG([
            _tx("X", fee=100),
            _tx("Y", fee=200),
            _tx("Z", fee=300),
        ])
        order = dag.topological_order()
        assert set(order) == {"X", "Y", "Z"}

    def test_cycle_raises_error(self):
        """Topological sort on a cyclic graph should raise DAGError."""
        txs = [
            _tx("A"),
            _tx("B", parents=("A",)),
        ]
        dag = TransactionDAG(txs)
        # Manually inject cycle
        dag._children["B"].append("A")
        dag._parents["A"].append("B")

        with pytest.raises(DAGError, match="Cycle detected"):
            dag.topological_order()


class TestDAGProperties:
    """Tests for DAG property accessors."""

    def test_get_transaction(self):
        """Look up transaction by txid."""
        tx = _tx("abc", fee=5000, weight=200)
        dag = TransactionDAG([tx])
        result = dag.get_transaction("abc")
        assert result is not None
        assert result.fee == 5000

    def test_get_transaction_missing(self):
        """Missing txid returns None."""
        dag = TransactionDAG([_tx("abc")])
        assert dag.get_transaction("xyz") is None

    def test_repr(self):
        """repr should include transaction count and root count."""
        dag = TransactionDAG([_tx("A"), _tx("B")])
        r = repr(dag)
        assert "2" in r
