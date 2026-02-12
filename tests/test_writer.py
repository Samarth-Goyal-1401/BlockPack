"""Tests for blockpack.writer — block file and summary output."""

import io
from pathlib import Path

from blockpack.models import MAX_BLOCK_WEIGHT, BlockSummary
from blockpack.writer import write_block, write_summary


class TestWriteBlock:
    """Tests for the write_block function."""

    def test_writes_txids_one_per_line(self, tmp_path: Path):
        """Each txid should appear on its own line."""
        output = tmp_path / "block.txt"
        write_block(["tx1", "tx2", "tx3"], output)

        lines = output.read_text().strip().splitlines()
        assert lines == ["tx1", "tx2", "tx3"]

    def test_empty_block(self, tmp_path: Path):
        """Empty block produces an empty file."""
        output = tmp_path / "block.txt"
        write_block([], output)

        content = output.read_text()
        assert content == ""

    def test_creates_parent_directories(self, tmp_path: Path):
        """Parent directories are created automatically."""
        output = tmp_path / "subdir" / "nested" / "block.txt"
        write_block(["tx1"], output)

        assert output.exists()
        assert output.read_text().strip() == "tx1"

    def test_preserves_order(self, tmp_path: Path):
        """Output order must match input order."""
        txids = ["charlie", "alpha", "bravo"]
        output = tmp_path / "block.txt"
        write_block(txids, output)

        lines = output.read_text().strip().splitlines()
        assert lines == txids


class TestWriteSummary:
    """Tests for the write_summary function."""

    def test_summary_contains_key_fields(self):
        """Summary output should contain all key statistics."""
        summary = BlockSummary(
            total_transactions=42,
            total_weight=3_500_000,
            total_fee=250_000,
            utilization_pct=87.50,
            avg_fee_rate=0.0714,
            min_fee_rate=0.01,
            max_fee_rate=5.0,
        )
        buf = io.StringIO()
        write_summary(summary, output=buf)
        text = buf.getvalue()

        assert "42" in text
        assert "3,500,000" in text
        assert "250,000" in text
        assert "87.50%" in text
        assert "BlockPack" in text

    def test_remaining_capacity_in_summary(self):
        """Summary should show remaining block capacity."""
        summary = BlockSummary(
            total_transactions=10,
            total_weight=3_000_000,
            total_fee=100_000,
            utilization_pct=75.0,
            avg_fee_rate=0.0333,
            min_fee_rate=0.01,
            max_fee_rate=0.10,
        )
        buf = io.StringIO()
        write_summary(summary, output=buf)
        text = buf.getvalue()

        expected_remaining = MAX_BLOCK_WEIGHT - 3_000_000
        assert f"{expected_remaining:,}" in text

    def test_summary_formatting(self):
        """Summary should have separator lines and labels."""
        summary = BlockSummary(
            total_transactions=1,
            total_weight=100,
            total_fee=500,
            utilization_pct=0.0025,
            avg_fee_rate=5.0,
            min_fee_rate=5.0,
            max_fee_rate=5.0,
        )
        buf = io.StringIO()
        write_summary(summary, output=buf)
        text = buf.getvalue()

        assert "=" * 60 in text
        assert "Transactions included:" in text
        assert "Total weight:" in text
        assert "Total fees:" in text
        assert "Block utilization:" in text
        assert "Avg fee rate:" in text
