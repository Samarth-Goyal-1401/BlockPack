"""
Output writer for assembled blocks.

Writes the ordered block transaction list and summary statistics
to files and streams. The block output format is a simple newline-
delimited list of txids — one per line — matching the expected
block.txt format used by mempool tooling and grading scripts.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TextIO

from .models import BlockSummary


def write_block(txids: list[str], output_path: Path) -> None:
    """Write ordered transaction IDs to a block file.

    Format: one txid per line, no header, no trailing blank line.

    Args:
        txids: Ordered list of transaction IDs.
        output_path: Path to write the block file. Parent directories
                     are created automatically.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="\n") as f:
        for txid in txids:
            f.write(f"{txid}\n")


def write_summary(
    summary: BlockSummary,
    output: TextIO = sys.stdout,
) -> None:
    """Write block summary statistics to a stream.

    Formats a human-readable summary of block assembly results
    including transaction count, weight utilization, total fees,
    and fee rate distribution.

    Args:
        summary: BlockSummary computed from the assembled block.
        output: Output stream (default: stdout).
    """
    output.write("\n")
    output.write("=" * 60 + "\n")
    output.write("  BlockPack — Block Assembly Summary\n")
    output.write("=" * 60 + "\n")
    output.write(
        f"  Transactions included: {summary.total_transactions}\n"
    )
    output.write(
        f"  Total weight:          {summary.total_weight:,} WU\n"
    )
    output.write(
        f"  Total fees:            {summary.total_fee:,} sat\n"
    )
    output.write(
        f"  Block utilization:     {summary.utilization_pct:.2f}%\n"
    )
    output.write(
        f"  Remaining capacity:    {summary.remaining_weight:,} WU\n"
    )
    output.write(
        f"  Avg fee rate:          {summary.avg_fee_rate:.4f} sat/WU\n"
    )
    output.write(
        f"  Min fee rate:          {summary.min_fee_rate:.4f} sat/WU\n"
    )
    output.write(
        f"  Max fee rate:          {summary.max_fee_rate:.4f} sat/WU\n"
    )
    output.write("=" * 60 + "\n")
