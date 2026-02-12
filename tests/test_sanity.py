from blockpack.models import Transaction
from blockpack.dag import TransactionDAG
from blockpack.selector import AncestorFeeRateSelector

def test_sanity_missing_parent():
    """
    Ensure we NEVER select a child without its parent.
    Setup: Parent (Low Fee), Child (High Fee).
    """
    # Parent: 1 sat/WU (Low)
    # Child: 10 sat/WU (High)
    txs = [
        Transaction("parent", 100, 100),
        Transaction("child", 1000, 100, parents=("parent",)),
    ]
    dag = TransactionDAG(txs)
    selector = AncestorFeeRateSelector()
    
    # Select with limit that fits both (200 WU)
    block = selector.select(dag, max_weight=200)
    
    # Must contain both, parent first
    assert block == ["parent", "child"]
    
def test_sanity_strict_ordering():
    """
    Ensure topological order is strictly enforced A -> B -> C.
    """
    txs = [
        Transaction("A", 100, 100),
        Transaction("B", 100, 100, parents=("A",)),
        Transaction("C", 100, 100, parents=("B",)),
    ]
    dag = TransactionDAG(txs)
    selector = AncestorFeeRateSelector()
    block = selector.select(dag, max_weight=300)
    
    assert block == ["A", "B", "C"]
    
def test_dust_filler():
    """
    Ensure the dust filler picks up small transactions at the end.
    """
    # Main package: 1000 fee / 100 weight = 10 sat/WU
    # Dust: 5 fee / 1 weight = 5 sat/WU (Low, but fits)
    # Capacity: 105
    
    # If standard greedy ran for 'dust', it might be skipped if it was compared against
    # a huge package that didn't fit.
    # But here, we just want to see it included.
    
    txs = [
        Transaction("big_standard", 1000, 100),
        Transaction("dust", 5, 1),
    ]
    dag = TransactionDAG(txs)
    selector = AncestorFeeRateSelector()
    block = selector.select(dag, max_weight=105)
    
    assert "dust" in block
    assert len(block) == 2
