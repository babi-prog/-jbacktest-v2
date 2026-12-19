"""Synthetic parquet builders for Phase 2 tests (pyarrow, no pandas)."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from backend.store.parquet_store import ParquetStore

UTC = dt.UTC
# 2024-03-01T08:00:00Z (a Friday, aligned to 15m/1h/1d US sessions).
BASE_TS = int(dt.datetime(2024, 3, 1, 8, 0, tzinfo=UTC).timestamp())
BAR_SCHEMA = pa.schema(
    [
        ("ts", pa.timestamp("s", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.float64()),
    ]
)

Row = tuple[int, float, float, float, float, float]


def rows_from_ohlc(
    ohlc: Sequence[tuple[float, float, float, float]],
    start_ts: int = BASE_TS,
    step_s: int = 60,
    volume: float = 1.0,
) -> list[Row]:
    """Build timestamped rows from ``(open, high, low, close)`` tuples."""
    return [
        (start_ts + index * step_s, float(o), float(h), float(lo), float(c), float(volume))
        for index, (o, h, lo, c) in enumerate(ohlc)
    ]


def simple_rows(
    n: int,
    start_ts: int = BASE_TS,
    step_s: int = 60,
    start_price: float = 100.0,
) -> list[Row]:
    """Deterministic varied OHLCV series with distinct highs/lows and volumes."""
    rows: list[Row] = []
    for index in range(n):
        base = start_price + index * 0.5
        open_ = base
        close = base + (0.25 if index % 2 == 0 else -0.25)
        high = max(open_, close) + 0.5
        low = min(open_, close) - 0.5
        rows.append(
            (start_ts + index * step_s, open_, high, low, close, 10.0 + index)
        )
    return rows


def _ts_array(timestamps: Sequence[int]) -> pa.Array:
    return pa.array(np.asarray(timestamps, dtype=np.int64), type=pa.int64()).cast(
        pa.timestamp("s", tz="UTC")
    )


def write_meta(
    data_dir: Path, symbol: str, rows: int, timeframe_s: int, first: int, last: int
) -> None:
    payload = {
        "symbol": symbol,
        "timeframe_s": int(timeframe_s),
        "rows": int(rows),
        "first_ts": int(first),
        "last_ts": int(last),
        "source_tz": "UTC",
    }
    (data_dir / f"{symbol}.meta.json").write_text(json.dumps(payload), encoding="utf-8")


def write_symbol_parquet(
    data_dir: Path,
    symbol: str,
    rows: Sequence[Row],
    timeframe_s: int = 60,
    write_meta_file: bool = True,
) -> Path:
    """Write ``rows`` into ``{data_dir}/{symbol}.parquet`` plus meta sidecar."""
    if not rows:
        raise ValueError("rows must not be empty")
    data_dir.mkdir(parents=True, exist_ok=True)
    table = pa.table(
        {
            "ts": _ts_array([row[0] for row in rows]),
            "open": pa.array([row[1] for row in rows], type=pa.float64()),
            "high": pa.array([row[2] for row in rows], type=pa.float64()),
            "low": pa.array([row[3] for row in rows], type=pa.float64()),
            "close": pa.array([row[4] for row in rows], type=pa.float64()),
            "volume": pa.array([row[5] for row in rows], type=pa.float64()),
        },
        schema=BAR_SCHEMA,
    )
    path = data_dir / f"{symbol}.parquet"
    pq.write_table(table, path, compression="zstd")
    if write_meta_file:
        write_meta(data_dir, symbol, len(rows), timeframe_s, rows[0][0], rows[-1][0])
    return path


def write_large_symbol(
    data_dir: Path,
    symbol: str,
    rows: int = 2_000_000,
    timeframe_s: int = 60,
    batch_rows: int = 100_000,
) -> Path:
    """Stream a large synthetic parquet without materialising all rows."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / f"{symbol}.parquet"
    writer = pq.ParquetWriter(str(path), BAR_SCHEMA, compression="zstd")
    try:
        for start in range(0, rows, batch_rows):
            count = min(batch_rows, rows - start)
            index = np.arange(start, start + count, dtype=np.int64)
            base = 2000.0 + (index % 500) * 0.1
            open_ = base
            close = base + 0.05
            table = pa.table(
                {
                    "ts": _ts_array(BASE_TS + index * timeframe_s),
                    "open": pa.array(open_, type=pa.float64()),
                    "high": pa.array(base + 0.5, type=pa.float64()),
                    "low": pa.array(base - 0.5, type=pa.float64()),
                    "close": pa.array(close, type=pa.float64()),
                    "volume": pa.array(np.ones(count), type=pa.float64()),
                },
                schema=BAR_SCHEMA,
            )
            writer.write_table(table)
    finally:
        writer.close()
    write_meta(
        data_dir,
        symbol,
        rows,
        timeframe_s,
        BASE_TS,
        BASE_TS + (rows - 1) * timeframe_s,
    )
    return path


def make_store(data_dir: Path) -> ParquetStore:
    return ParquetStore(data_dir)
