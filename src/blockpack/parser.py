"""
Mempool transaction parser.

Parses CSV-formatted mempool snapshots into Transaction objects.
Format: txid,fee,weight,parent1;parent2;...

Design Decision: We validate eagerly during parsing rather than
deferring to a later stage. This follows the "fail fast" principle —
invalid data is caught immediately with clear error messages referencing
the exact line number. Real mempool data can be messy (duplicate txids,
negative fees from malformed exports), so robust error handling is
essential for production tooling.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .models import Transaction


class ParseError(Exception):
    """Raised when mempool data cannot be parsed."""


def parse_mempool(filepath: Path) -> list[Transaction]:
    """Parse a CSV mempool file into a list of Transaction objects.

    Expected CSV format (no header row):
        txid,fee,weight,parent_txids

    Where parent_txids is a semicolon-separated list of parent transaction
    IDs, or empty if the transaction has no unconfirmed parents.

    Lines starting with '#' are treated as comments and skipped.
    Empty lines are skipped.

    Args:
        filepath: Path to the CSV mempool file.

    Returns:
        List of parsed Transaction objects, preserving file order.

    Raises:
        ParseError: If the file contains invalid or duplicate data.
        FileNotFoundError: If the file does not exist.
    """
    filepath = Path(filepath)
    if not filepath.exists():
        raise FileNotFoundError(f"Mempool file not found: {filepath}")

    transactions: list[Transaction] = []
    seen_txids: set[str] = set()

    try:
        with open(filepath, newline="") as f:
            reader = csv.reader(f)
            for line_no, row in enumerate(reader, start=1):
                # Skip empty lines and comments
                if not row or row[0].strip().startswith("#"):
                    continue

                tx = _parse_row(row, line_no)

                if tx.txid in seen_txids:
                    raise ParseError(
                        f"Line {line_no}: Duplicate txid '{tx.txid}'"
                    )
                seen_txids.add(tx.txid)
                transactions.append(tx)
    except csv.Error as e:
        raise ParseError(f"CSV parsing error: {e}") from e

    return transactions


def _parse_row(row: list[str], line_no: int) -> Transaction:
    """Parse a single CSV row into a Transaction.

    Args:
        row: List of CSV field values.
        line_no: 1-based line number for error reporting.

    Returns:
        Parsed Transaction.

    Raises:
        ParseError: If the row contains invalid data.
    """
    if len(row) < 3:
        raise ParseError(
            f"Line {line_no}: Expected at least 3 fields "
            f"(txid, fee, weight), got {len(row)}"
        )

    txid = row[0].strip()
    if not txid:
        raise ParseError(f"Line {line_no}: Empty txid")

    # --- Fee ---
    try:
        fee = int(row[1].strip())
    except ValueError:
        raise ParseError(
            f"Line {line_no}: Invalid fee value '{row[1].strip()}'"
        )

    if fee < 0:
        raise ParseError(f"Line {line_no}: Negative fee ({fee})")

    # --- Weight ---
    try:
        weight = int(row[2].strip())
    except ValueError:
        raise ParseError(
            f"Line {line_no}: Invalid weight value '{row[2].strip()}'"
        )

    if weight <= 0:
        raise ParseError(
            f"Line {line_no}: Weight must be positive, got {weight}"
        )

    # --- Parent txids (optional 4th field, semicolon-separated) ---
    parents: tuple[str, ...] = ()
    if len(row) >= 4 and row[3].strip():
        parents = tuple(
            p.strip() for p in row[3].split(";") if p.strip()
        )

    return Transaction(txid=txid, fee=fee, weight=weight, parents=parents)
