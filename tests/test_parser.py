"""Tests for blockpack.parser — mempool CSV parsing."""

import pytest
from pathlib import Path

from blockpack.parser import parse_mempool, ParseError


@pytest.fixture
def tmp_csv(tmp_path: Path):
    """Helper to create temporary CSV files for testing."""
    def _write(content: str, filename: str = "mempool.csv") -> Path:
        p = tmp_path / filename
        p.write_text(content)
        return p
    return _write


class TestParseMempool:
    """Tests for the parse_mempool function."""

    def test_basic_parsing(self, tmp_csv):
        """Parse a valid CSV with no parents."""
        csv = tmp_csv("tx1,1000,200,\ntx2,2000,300,\n")
        txs = parse_mempool(csv)
        assert len(txs) == 2
        assert txs[0].txid == "tx1"
        assert txs[0].fee == 1000
        assert txs[0].weight == 200
        assert txs[0].parents == ()

    def test_parsing_with_parents(self, tmp_csv):
        """Parse transactions with parent dependencies."""
        csv = tmp_csv("tx1,1000,200,\ntx2,2000,300,tx1\n")
        txs = parse_mempool(csv)
        assert txs[1].parents == ("tx1",)

    def test_multiple_parents(self, tmp_csv):
        """Parse transactions with multiple semicolon-separated parents."""
        csv = tmp_csv("tx1,100,100,\ntx2,200,100,\ntx3,300,100,tx1;tx2\n")
        txs = parse_mempool(csv)
        assert txs[2].parents == ("tx1", "tx2")

    def test_skip_comments(self, tmp_csv):
        """Lines starting with # should be skipped."""
        csv = tmp_csv("# This is a comment\ntx1,1000,200,\n")
        txs = parse_mempool(csv)
        assert len(txs) == 1
        assert txs[0].txid == "tx1"

    def test_skip_empty_lines(self, tmp_csv):
        """Empty lines should be skipped."""
        csv = tmp_csv("tx1,1000,200,\n\ntx2,2000,300,\n")
        txs = parse_mempool(csv)
        assert len(txs) == 2

    def test_file_not_found(self):
        """FileNotFoundError for missing files."""
        with pytest.raises(FileNotFoundError):
            parse_mempool(Path("/nonexistent/mempool.csv"))

    def test_duplicate_txid(self, tmp_csv):
        """Duplicate txids should raise ParseError."""
        csv = tmp_csv("tx1,1000,200,\ntx1,2000,300,\n")
        with pytest.raises(ParseError, match="Duplicate txid"):
            parse_mempool(csv)

    def test_insufficient_fields(self, tmp_csv):
        """Rows with fewer than 3 fields should raise ParseError."""
        csv = tmp_csv("tx1,1000\n")
        with pytest.raises(ParseError, match="at least 3 fields"):
            parse_mempool(csv)

    def test_empty_txid(self, tmp_csv):
        """Empty txid field should raise ParseError."""
        csv = tmp_csv(",1000,200,\n")
        with pytest.raises(ParseError, match="Empty txid"):
            parse_mempool(csv)

    def test_invalid_fee(self, tmp_csv):
        """Non-integer fee should raise ParseError."""
        csv = tmp_csv("tx1,abc,200,\n")
        with pytest.raises(ParseError, match="Invalid fee"):
            parse_mempool(csv)

    def test_negative_fee(self, tmp_csv):
        """Negative fee should raise ParseError."""
        csv = tmp_csv("tx1,-100,200,\n")
        with pytest.raises(ParseError, match="Negative fee"):
            parse_mempool(csv)

    def test_invalid_weight(self, tmp_csv):
        """Non-integer weight should raise ParseError."""
        csv = tmp_csv("tx1,1000,xyz,\n")
        with pytest.raises(ParseError, match="Invalid weight"):
            parse_mempool(csv)

    def test_zero_weight(self, tmp_csv):
        """Zero weight should raise ParseError."""
        csv = tmp_csv("tx1,1000,0,\n")
        with pytest.raises(ParseError, match="positive"):
            parse_mempool(csv)

    def test_negative_weight(self, tmp_csv):
        """Negative weight should raise ParseError."""
        csv = tmp_csv("tx1,1000,-200,\n")
        with pytest.raises(ParseError, match="positive"):
            parse_mempool(csv)

    def test_whitespace_handling(self, tmp_csv):
        """Fields with extra whitespace should be trimmed."""
        csv = tmp_csv("  tx1  , 1000  , 200  , \n")
        txs = parse_mempool(csv)
        assert txs[0].txid == "tx1"
        assert txs[0].fee == 1000
        assert txs[0].weight == 200

    def test_no_parent_field(self, tmp_csv):
        """Rows with only 3 fields (no parent column) should work."""
        csv = tmp_csv("tx1,1000,200\n")
        txs = parse_mempool(csv)
        assert txs[0].parents == ()

    def test_empty_file(self, tmp_csv):
        """Empty file should return empty list."""
        csv = tmp_csv("")
        txs = parse_mempool(csv)
        assert txs == []

    def test_comments_only_file(self, tmp_csv):
        """File with only comments should return empty list."""
        csv = tmp_csv("# comment 1\n# comment 2\n")
        txs = parse_mempool(csv)
        assert txs == []

    def test_preserves_file_order(self, tmp_csv):
        """Returned transactions should maintain file order."""
        csv = tmp_csv("tx_c,100,100,\ntx_a,200,100,\ntx_b,300,100,\n")
        txs = parse_mempool(csv)
        assert [tx.txid for tx in txs] == ["tx_c", "tx_a", "tx_b"]
