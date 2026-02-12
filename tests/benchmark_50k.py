import time
import random
from blockpack.models import Transaction, MAX_BLOCK_WEIGHT
from blockpack.dag import TransactionDAG
from blockpack.selector import AncestorFeeRateSelector

def test_performance_50k():
    print("Generating 50,000 synthetic transactions...")
    transactions = []
    # Create 50k transactions
    # Structure:
    # - 10k roots
    # - 40k children/descendants with random parents from previous batch
    
    # 1. Roots
    for i in range(10000):
        txid = f"root_{i}"
        fee = random.randint(1000, 100000)
        weight = random.randint(200, 4000)
        transactions.append(Transaction(txid, fee, weight))
        
    # 2. Descendants (chains and diamonds)
    parent_pool = [t.txid for t in transactions]
    
    for i in range(40000):
        txid = f"child_{i}"
        fee = random.randint(1000, 100000)
        weight = random.randint(200, 4000)
        
        # Randomly pick 1 or 2 parents from the pool
        num_parents = random.choice([1, 1, 1, 2])
        parents = tuple(random.sample(parent_pool, k=min(len(parent_pool), num_parents)))
        
        transactions.append(Transaction(txid, fee, weight, parents))
        
        # Add to pool for potential future children (DAG structure)
        # Keep pool size manageable or just append? 
        # To simulate deep chains, we should append.
        if random.random() < 0.1: # 10% chance to become a parent
             parent_pool.append(txid)
             
    print(f"Generated {len(transactions)} transactions.")
    
    print("Building DAG...")
    start_dag = time.perf_counter()
    dag = TransactionDAG(transactions)
    print(f"DAG build time: {time.perf_counter() - start_dag:.4f}s")
    
    selector = AncestorFeeRateSelector()
    
    print("Selecting block...")
    start_select = time.perf_counter()
    block = selector.select(dag)
    duration = time.perf_counter() - start_select
    
    print(f"Selection time: {duration:.4f}s")
    print(f"Block size: {len(block)} transactions")
    
    # Assert performance threshold (e.g., < 5 seconds for 50k is reasonable for Python)
    # The naive O(N^2) would take minutes.
    assert duration < 10.0, f"Selection too slow: {duration:.4f}s"

if __name__ == "__main__":
    test_performance_50k()
