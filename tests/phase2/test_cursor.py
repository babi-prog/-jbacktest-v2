"""CandleCursor chunking, continuity, EOF and forward-only behaviour."""

from __future__ import annotations

from pathlib import Path

import pytest
from factories import BASE_TS, simple_rows, write_symbol_parquet

from backend.engine.cursor import CandleCursor
from backend.engine.models import Bar
from backend.store.parquet_store import ParquetStore

ROWS = 50
N = 50


@pytest.fixture
def cursor_store(tmp_path: Path):
    data_dir = tmp_path / "data"
    rows = simple_rows(ROWS, start_ts=BASE_TS)
    write_symbol_parquet(data_dir, "XAUUSD", rows)
    store = ParquetStore(data_dir)
    try:
        yield store, rows
    finally:
        store.close()


def test_cursor_reads_all_bars_across_chunk_boundaries(cursor_store) -> None:
    store, rows = cursor_store
    cursor = CandleCursor(store, "XAUUSD", BASE_TS, chunk_rows=7)
    collected: list[Bar] = []
    while True:
        peeked = cursor.peek_ts()
        item = cursor.next()
        if item is None:
            assert peeked is None
            break
        assert item.ts == peeked
        collected.append(item)
        assert cursor._chunk is None or len(cursor._chunk) <= 7
        assert cursor.last_ts == item.ts
    assert len(collected) == ROWS
    assert [b.ts for b in collected] == [r[0] for r in rows]
    assert all(b.ts == BASE_TS + i * 60 for i, b in enumerate(collected))
    assert [b.o for b in collected] == [r[1] for r in rows]
    assert [b.h for b in collected] == [r[2] for r in rows]
    assert [b.l for b in collected] == [r[3] for r in rows]
    assert [b.c for b in collected] == [r[4] for r in rows]
    assert [b.v for b in collected] == [r[5] for r in rows]
    # EOF is sticky.
    assert cursor.next() is None
    assert cursor.peek_ts() is None
    assert cursor.next() is None


def test_cursor_chunk_rows_one_is_continuous(cursor_store) -> None:
    store, rows = cursor_store
    cursor = CandleCursor(store, "XAUUSD", BASE_TS, chunk_rows=1)
    timestamps = []
    while (item := cursor.next()) is not None:
        timestamps.append(item.ts)
        assert cursor._chunk is not None and len(cursor._chunk) == 1
    assert timestamps == [r[0] for r in rows]


def test_cursor_start_before_between_and_after(cursor_store) -> None:
    store, _rows = cursor_store
    before = CandleCursor(store, "XAUUSD", BASE_TS - 10_000, chunk_rows=4)
    assert before.peek_ts() == BASE_TS
    assert before.next().ts == BASE_TS  # type: ignore[union-attr]

    between_ts = BASE_TS + 10 * 60 + 30
    between = CandleCursor(store, "XAUUSD", between_ts, chunk_rows=4)
    assert between.peek_ts() == BASE_TS + 11 * 60
    assert between.next().ts == BASE_TS + 11 * 60  # type: ignore[union-attr]

    after = CandleCursor(store, "XAUUSD", BASE_TS + ROWS * 60, chunk_rows=4)
    assert after.peek_ts() is None
    assert after.next() is None


def test_cursor_is_monotonic(cursor_store) -> None:
    store, _rows = cursor_store
    cursor = CandleCursor(store, "XAUUSD", BASE_TS, chunk_rows=3)
    previous = -1
    while (item := cursor.next()) is not None:
        assert item.ts > previous
        previous = item.ts
    with pytest.raises(ValueError):
        CandleCursor(store, "XAUUSD", BASE_TS, chunk_rows=0)
