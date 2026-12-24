"""Converter rejects path-traversal symbols before any filesystem work."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.convert_raw_to_parquet import main


@pytest.mark.parametrize(
    "symbol", ["../../victim", "../victim", "a/b", "a\\b", "..", ".hidden", "a b", ""]
)
def test_traversal_symbol_rejected_and_victim_intact(tmp_path: Path, symbol: str) -> None:
    victim = tmp_path / "victim"
    victim.mkdir()
    keep = victim / "keep.txt"
    keep.write_text("keep", encoding="utf-8")
    rc = main(
        [
            "--input", str(tmp_path / "raw.csv"),
            "--symbol", symbol,
            "--out-dir", str(tmp_path / "a" / "data"),
        ]
    )
    assert rc == 2
    assert keep.read_text(encoding="utf-8") == "keep"
