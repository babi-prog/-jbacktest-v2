#!/usr/bin/env python
"""Print parquet schema, row groups, row count, ts range and timeframe."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow.parquet as pq


def inspect(path: Path) -> int:
    if not path.is_file():
        print(f"error: not found: {path}")
        return 2
    parquet_file = pq.ParquetFile(path)
    meta = parquet_file.metadata
    print(f"file: {path}")
    print(f"rows: {meta.num_rows}")
    print("schema:")
    print(parquet_file.schema_arrow)
    print(f"row_groups: {meta.num_row_groups}")
    for index in range(meta.num_row_groups):
        group = meta.row_group(index)
        print(f"  rg[{index}]: rows={group.num_rows} bytes={group.total_byte_size}")
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone='UTC'")
    con.execute("SET memory_limit='1GB'")
    try:
        source = "'" + str(path).replace("'", "''") + "'"
        low, high = con.execute(
            f"SELECT epoch(min(ts))::BIGINT, epoch(max(ts))::BIGINT FROM read_parquet({source})"
        ).fetchone()
        if low is None or high is None:
            print("min_ts: none")
            print("max_ts: none")
            print("timeframe_s: n/a")
            print("timeframe: n/a")
            return 0
        print(f"min_ts: {int(low)} ({datetime.fromtimestamp(int(low), UTC).isoformat()})")
        print(f"max_ts: {int(high)} ({datetime.fromtimestamp(int(high), UTC).isoformat()})")
        timeframe_s = _timeframe_from_sidecar(path)
        if timeframe_s is None:
            row = con.execute(
                "SELECT median(delta) FROM ("
                "  SELECT epoch(ts) - lag(epoch(ts)) OVER (ORDER BY ts) AS delta FROM ("
                f"    SELECT ts FROM read_parquet({source}) ORDER BY ts LIMIT 10000"
                "  )"
                ") WHERE delta IS NOT NULL"
            ).fetchone()
            timeframe_s = int(row[0]) if row and row[0] is not None else None
        print(f"timeframe_s: {timeframe_s}")
        print(f"timeframe: {_label(timeframe_s)}")
    finally:
        con.close()
    return 0


def _timeframe_from_sidecar(path: Path) -> int | None:
    sidecar = path.with_name(path.stem + ".meta.json")
    if not sidecar.is_file():
        return None
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        return int(data["timeframe_s"])
    except (KeyError, TypeError, ValueError, OSError):
        return None


def _label(timeframe_s: int | None) -> str:
    if timeframe_s is None:
        return "n/a"
    labels = {
        60: "1m",
        300: "5m",
        900: "15m",
        1800: "30m",
        3600: "1h",
        14400: "4h",
        86400: "1d",
        604800: "1w",
    }
    return labels.get(timeframe_s, f"{timeframe_s}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet", type=Path, help="path to a {SYMBOL}.parquet file")
    args = parser.parse_args(argv)
    return inspect(args.parquet)


if __name__ == "__main__":
    raise SystemExit(main())
