"""
Command-line interface for BlockPack.

Pipeline: CLI → Parser → DAG Builder → Validator → Selector → Writer

Subcommands:
    assemble  — Build an optimal block from a mempool CSV snapshot.
    validate  — Validate an existing block.txt against mempool data.

Usage Examples:
    blockpack assemble data/mempool.csv -o block.txt
    blockpack assemble data/mempool.csv --strategy simple
    blockpack validate block.txt data/mempool.csv
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .dag import DAGError, TransactionDAG
from .models import MAX_BLOCK_WEIGHT
from .parser import ParseError, parse_mempool
from .selector import (
    AncestorFeeRateSelector,
    SelectionStrategy,
    SimpleFeeRateSelector,
)
from .validator import compute_block_summary, validate_block
from .writer import write_block, write_summary

# Registry of available selection strategies.
# Extension Point: add new strategies here after implementing them.
STRATEGIES: dict[str, type[SelectionStrategy]] = {
    "ancestor": AncestorFeeRateSelector,
    "simple": SimpleFeeRateSelector,
}


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="blockpack",
        description=(
            "BlockPack: Mempool Fee-Optimal Block Assembler. "
            "Selects transactions from a mempool snapshot to maximize "
            "miner revenue within Bitcoin's 4,000,000 WU block weight limit."
        ),
    )

    subparsers = parser.add_subparsers(
        dest="command", help="Available commands"
    )

    # --- assemble subcommand ---
    assemble = subparsers.add_parser(
        "assemble",
        help="Assemble an optimal block from mempool transactions.",
    )
    assemble.add_argument(
        "mempool",
        type=Path,
        help="Path to mempool CSV file.",
    )
    assemble.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("block.txt"),
        help="Output path for the block file (default: block.txt).",
    )
    assemble.add_argument(
        "-s",
        "--strategy",
        choices=list(STRATEGIES.keys()),
        default="ancestor",
        help="Selection strategy (default: ancestor).",
    )
    assemble.add_argument(
        "--max-weight",
        type=int,
        default=MAX_BLOCK_WEIGHT,
        help=f"Max block weight in WU (default: {MAX_BLOCK_WEIGHT:,}).",
    )

    # --- validate subcommand ---
    validate_cmd = subparsers.add_parser(
        "validate",
        help="Validate an existing block against mempool data.",
    )
    validate_cmd.add_argument(
        "block",
        type=Path,
        help="Path to block.txt file to validate.",
    )
    validate_cmd.add_argument(
        "mempool",
        type=Path,
        help="Path to mempool CSV file.",
    )

    return parser


# ------------------------------------------------------------------
# Subcommand handlers
# ------------------------------------------------------------------


def cmd_assemble(args: argparse.Namespace) -> int:
    """Execute the 'assemble' subcommand."""
    try:
        # 1. Parse mempool
        print(f"[*] Parsing mempool: {args.mempool}")
        transactions = parse_mempool(args.mempool)
        print(f"    Loaded {len(transactions)} transactions")

        # 2. Build DAG
        print("[*] Building transaction dependency graph...")
        dag = TransactionDAG(transactions)

        if dag.has_cycles():
            print(
                "[!] ERROR: Dependency graph contains cycles.",
                file=sys.stderr,
            )
            return 1

        print(
            f"    DAG: {dag.size} nodes, "
            f"{len(dag.roots)} root transactions"
        )

        # 3. Select transactions
        strategy = STRATEGIES[args.strategy]()
        print(
            f"[*] Selecting transactions (strategy: {args.strategy})..."
        )

        start = time.perf_counter()
        block_txids = strategy.select(dag, max_weight=args.max_weight)
        elapsed = time.perf_counter() - start
        print(f"    Selection completed in {elapsed:.4f}s")

        # 4. Validate the assembled block
        is_valid, errors = validate_block(
            block_txids, dag, args.max_weight
        )
        if not is_valid:
            print("[!] Block validation FAILED:", file=sys.stderr)
            for err in errors:
                print(f"    - {err}", file=sys.stderr)
            return 1

        # 5. Write output
        write_block(block_txids, args.output)
        print(f"[*] Block written to: {args.output}")

        # 6. Display summary
        summary = compute_block_summary(block_txids, dag)
        write_summary(summary)

        return 0

    except (ParseError, DAGError) as e:
        print(f"[!] ERROR: {e}", file=sys.stderr)
        return 1
    except FileNotFoundError as e:
        print(f"[!] ERROR: {e}", file=sys.stderr)
        return 1


def cmd_validate(args: argparse.Namespace) -> int:
    """Execute the 'validate' subcommand."""
    try:
        # Parse mempool
        transactions = parse_mempool(args.mempool)
        dag = TransactionDAG(transactions)

        # Read block file
        if not args.block.exists():
            print(
                f"[!] ERROR: Block file not found: {args.block}",
                file=sys.stderr,
            )
            return 1

        block_txids = [
            line.strip()
            for line in args.block.read_text().splitlines()
            if line.strip()
        ]

        # Validate
        is_valid, errors = validate_block(block_txids, dag)

        if is_valid:
            print("[✓] Block is valid!")
            summary = compute_block_summary(block_txids, dag)
            write_summary(summary)
            return 0
        else:
            print("[✗] Block validation FAILED:")
            for err in errors:
                print(f"    - {err}")
            return 1

    except (ParseError, DAGError) as e:
        print(f"[!] ERROR: {e}", file=sys.stderr)
        return 1


def main() -> int:
    """CLI entrypoint. Returns exit code (0 = success)."""
    parser = build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "assemble":
        return cmd_assemble(args)
    elif args.command == "validate":
        return cmd_validate(args)

    return 0
