"""
BlockPack: Mempool Fee-Optimal Block Assembler.

A Bitcoin block template assembler that selects transactions from a
mempool snapshot to maximize miner revenue within the consensus block
weight limit (4,000,000 weight units per BIP 141).

Implements the ancestor fee rate greedy heuristic used by Bitcoin Core's
BlockAssembler (src/node/miner.cpp).
"""

__version__ = "0.1.0"
