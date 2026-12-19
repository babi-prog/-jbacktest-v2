"""Forward-only, chunk-buffered base-bar reader over ``ParquetStore.iter_bars``."""

from __future__ import annotations

from collections.abc import Iterator

from backend.engine.models import Bar
from backend.store.parquet_store import ParquetStore
from backend.store.schema import BarChunk


class CandleCursor:
    """Reveals one bar at a time. Holds at most one chunk (<= ``chunk_rows``)."""

    def __init__(
        self,
        store: ParquetStore,
        symbol: str,
        start_ts: int,
        chunk_rows: int = 20_000,
    ) -> None:
        if chunk_rows < 1:
            raise ValueError("chunk_rows must be >= 1")
        self._store = store
        self._symbol = symbol
        self._chunk_rows = int(chunk_rows)
        self._iter: Iterator[BarChunk] = store.iter_bars(
            symbol, int(start_ts), chunk_rows=self._chunk_rows
        )
        self._chunk: BarChunk | None = None
        self._index = 0
        self._exhausted = False
        self._last_ts: int | None = None

    @property
    def last_ts(self) -> int | None:
        return self._last_ts

    def _ensure_buffer(self) -> bool:
        while self._chunk is None or self._index >= len(self._chunk):
            if self._exhausted:
                return False
            try:
                self._chunk = next(self._iter)
            except StopIteration:
                self._exhausted = True
                self._chunk = None
                return False
            self._index = 0
        return True

    def next(self) -> Bar | None:
        """Return the next bar at or after ``start_ts``, or ``None`` at EOF."""
        while self._ensure_buffer():
            chunk = self._chunk
            assert chunk is not None
            index = self._index
            self._index += 1
            ts = int(chunk.ts[index])
            if self._last_ts is not None and ts <= self._last_ts:
                continue  # defensive: never move backwards on duplicate timestamps
            bar = Bar(
                ts=ts,
                o=float(chunk.o[index]),
                h=float(chunk.h[index]),
                l=float(chunk.l[index]),
                c=float(chunk.c[index]),
                v=float(chunk.v[index]),
            )
            self._last_ts = ts
            return bar
        return None

    def peek_ts(self) -> int | None:
        """Timestamp of the next bar without consuming it."""
        if not self._ensure_buffer():
            return None
        chunk = self._chunk
        assert chunk is not None
        return int(chunk.ts[self._index])
