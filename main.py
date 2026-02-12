#!/usr/bin/env python3
"""
BlockPack CLI entrypoint.

A Bitcoin block template assembler that selects transactions from a
mempool snapshot to maximize miner revenue within the 4,000,000 WU
block weight limit.

Usage:
    python main.py assemble data/mempool.csv -o block.txt
    python main.py validate block.txt data/mempool.csv
"""

import sys

from blockpack.cli import main

if __name__ == "__main__":
    sys.exit(main())
