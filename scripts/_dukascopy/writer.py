"""Atomic ZSTD parquet writer matching the existing converter schema."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from scripts._dukascopy.codec import MS_PER_MINUTE, Bar

ROW_GROUP_SIZE = 122_880
PARQUET_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("open", pa.float64(), nullable=False),
        pa.field("high", pa.float64(), nullable=False),
        pa.field("low", pa.float64(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.float64(), nullable=False),
    ]
)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class MonthParquetWriter:
    """Writes daily rows into the unified ``{SYMBOL}.parquet`` staging file."""

    def __init__(self, output_dir: Path, symbol: str) -> None:
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self.final_path = self._output_dir / f"{symbol}.parquet"
        self.tmp_path = self._output_dir / f"{symbol}.parquet.tmp"
        if self.tmp_path.exists():
            self.tmp_path.unlink()
        self._writer = pq.ParquetWriter(
            str(self.tmp_path), PARQUET_SCHEMA, compression="zstd"
        )
        self._last_ts: int | None = None
        self._closed = False

    def _assert_order(self, ts_values: list[int]) -> None:
        assert all(ts % MS_PER_MINUTE == 0 for ts in ts_values), (
            "bar ts values must be minute-aligned epoch ms"
        )
        assert all(left < right for left, right in pairwise(ts_values)), (
            "bar ts must be strictly ascending and unique"
        )
        if self._last_ts is not None:
            assert ts_values[0] > self._last_ts, (
                "bar ts must continue strictly after the previously written day"
            )

    def write_day(self, bars: list[Bar]) -> None:
        """Write one day's bars as one row group after checking sort invariants."""
        if self._closed:
            raise RuntimeError("writer is closed")
        if not bars:
            return
        ts_values = [bar.ts for bar in bars]
        self._assert_order(ts_values)
        table = pa.Table.from_arrays(
            [
                pa.array(
                    [_EPOCH + timedelta(milliseconds=ts) for ts in ts_values],
                    type=pa.timestamp("us", tz="UTC"),
                ),
                pa.array([bar.open for bar in bars], type=pa.float64()),
                pa.array([bar.high for bar in bars], type=pa.float64()),
                pa.array([bar.low for bar in bars], type=pa.float64()),
                pa.array([bar.close for bar in bars], type=pa.float64()),
                pa.array([bar.volume for bar in bars], type=pa.float64()),
            ],
            schema=PARQUET_SCHEMA,
        )
        self._writer.write_table(table, row_group_size=ROW_GROUP_SIZE)
        self._last_ts = ts_values[-1]

    def close(self) -> None:
        """Close the writer and atomically publish the final parquet file."""
        if self._closed:
            return
        self._writer.close()
        self._closed = True
        os.replace(self.tmp_path, self.final_path)

    def abort(self) -> None:
        """Close the writer and delete the staging file after a failure."""
        if self._closed:
            return
        self._closed = True
        try:
            self._writer.close()
        finally:
            if self.tmp_path.exists():
                self.tmp_path.unlink()
