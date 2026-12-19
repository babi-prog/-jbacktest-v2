"""Read-only DuckDB-backed store for per-symbol parquet files."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa

from backend.store.schema import BarChunk, SymbolMeta

DEFAULT_CHUNK_ROWS = 20_000
MAX_RESAMPLE_LIMIT = 2_000

_RESAMPLE_SQL = """
    WITH src AS (
        SELECT ts, open, high, low, close, volume
        FROM read_parquet({source})
        WHERE ts >= to_timestamp(CAST(? AS BIGINT))
          AND ts <= to_timestamp(CAST(? AS BIGINT))
    ), bucketed AS (
        SELECT ((epoch(ts)::BIGINT - CAST(? AS BIGINT)) // CAST(? AS BIGINT))
                   * CAST(? AS BIGINT) + CAST(? AS BIGINT) AS b,
               ts, open, high, low, close, volume
        FROM src
    ), agg AS (
        SELECT b,
               arg_min(open, ts) AS open,
               max(high) AS high,
               min(low) AS low,
               arg_max(close, ts) AS close,
               sum(volume) AS volume
        FROM bucketed
        GROUP BY b
        ORDER BY b DESC
        LIMIT ?
    )
    SELECT b AS ts, open, high, low, close, coalesce(volume, 0.0) AS volume
    FROM agg
    ORDER BY b ASC
"""


def _lit(value: str) -> str:
    """Quote a string as a DuckDB literal."""
    return "'" + value.replace("'", "''") + "'"


def _arrow_chunk(table: pa.Table) -> BarChunk:
    def floats(name: str) -> np.ndarray:
        column = table.column(name).combine_chunks().to_numpy(zero_copy_only=False)
        return np.ascontiguousarray(column, dtype=np.float64)

    ts = table.column("ts").combine_chunks().to_numpy(zero_copy_only=False)
    return BarChunk(
        ts=np.ascontiguousarray(ts, dtype=np.int64),
        o=floats("open"),
        h=floats("high"),
        l=floats("low"),
        c=floats("close"),
        v=floats("volume"),
    )


class ParquetStore:
    """Windowed reader over ``{SYMBOL}.parquet`` files in one data directory."""

    def __init__(
        self,
        data_dir: Path,
        memory_limit: str = "1GB",
        threads: int = 2,
        temp_dir: Path | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._lock = threading.Lock()
        self._closed = False
        self._con = duckdb.connect(":memory:")
        self._con.execute("SET TimeZone='UTC'")
        self._con.execute(f"SET memory_limit={_lit(memory_limit)}")
        self._con.execute(f"SET threads={int(threads)}")
        self._con.execute("SET preserve_insertion_order=false")
        tmp = Path(temp_dir) if temp_dir is not None else self._data_dir.parent / ".duckdb_tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        self._con.execute(f"SET temp_directory={_lit(str(tmp))}")

    # ------------------------------------------------------------------ paths
    def _path(self, symbol: str) -> Path:
        if not symbol or any(ch in symbol for ch in "/\\"):
            raise ValueError(f"invalid symbol: {symbol!r}")
        return self._data_dir / f"{symbol}.parquet"

    def _require_path(self, symbol: str) -> Path:
        path = self._path(symbol)
        if not path.exists():
            raise KeyError(symbol)
        return path

    # ------------------------------------------------------------------- meta
    def list_symbols(self) -> list[SymbolMeta]:
        names = {path.stem for path in self._data_dir.glob("*.parquet")}
        names |= {path.name[: -len(".meta.json")] for path in self._data_dir.glob("*.meta.json")}
        symbols: list[SymbolMeta] = []
        for name in sorted(names):
            try:
                symbols.append(self.meta(name))
            except KeyError:
                continue
        return symbols

    def meta(self, symbol: str) -> SymbolMeta:
        path = self._path(symbol)
        sidecar = self._data_dir / f"{symbol}.meta.json"
        if sidecar.exists():
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            return SymbolMeta(
                symbol=str(data.get("symbol", symbol)),
                timeframe_s=int(data["timeframe_s"]),
                rows=int(data["rows"]),
                first_ts=int(data["first_ts"]),
                last_ts=int(data["last_ts"]),
            )
        if path.exists():
            return self._fallback_meta(symbol, path)
        raise KeyError(symbol)

    def _fallback_meta(self, symbol: str, path: Path) -> SymbolMeta:
        source = _lit(str(path))
        with self._lock:
            rows = self._con.execute(
                "SELECT count(*), epoch(min(ts)), epoch(max(ts)) "
                f"FROM read_parquet({source})"
            ).fetchall()
            medians = self._con.execute(
                "SELECT median(delta) FROM ("
                "  SELECT epoch(ts) - lag(epoch(ts)) OVER (ORDER BY ts) AS delta"
                f"  FROM (SELECT ts FROM read_parquet({source}) ORDER BY ts LIMIT 1000)"
                ") WHERE delta IS NOT NULL"
            ).fetchall()
        count, first_ts, last_ts = rows[0]
        timeframe_s = medians[0][0] if medians else None
        return SymbolMeta(
            symbol=symbol,
            timeframe_s=int(timeframe_s) if timeframe_s is not None else 0,
            rows=int(count or 0),
            first_ts=int(first_ts) if first_ts is not None else 0,
            last_ts=int(last_ts) if last_ts is not None else 0,
        )

    # ------------------------------------------------------------------ reads
    def first_ts_at_or_after(self, symbol: str, ts: int) -> int | None:
        path = self._require_path(symbol)
        sql = (
            "SELECT epoch(ts)::BIGINT FROM read_parquet("
            f"{_lit(str(path))}) WHERE ts >= to_timestamp(CAST(? AS BIGINT)) "
            "ORDER BY ts LIMIT 1"
        )
        with self._lock:
            rows = self._con.execute(sql, [int(ts)]).fetchall()
        return int(rows[0][0]) if rows else None

    def iter_bars(
        self,
        symbol: str,
        start_ts: int,
        end_ts: int | None = None,
        chunk_rows: int = DEFAULT_CHUNK_ROWS,
    ) -> Iterator[BarChunk]:
        if chunk_rows < 1:
            raise ValueError("chunk_rows must be >= 1")
        path = self._require_path(symbol)
        source = _lit(str(path))
        cursor = int(start_ts)
        while True:
            sql = (
                "SELECT epoch(ts)::BIGINT AS ts, open, high, low, close, volume "
                f"FROM read_parquet({source}) "
                "WHERE ts >= to_timestamp(CAST(? AS BIGINT))"
            )
            params: list[object] = [cursor]
            if end_ts is not None:
                sql += " AND ts <= to_timestamp(CAST(? AS BIGINT))"
                params.append(int(end_ts))
            sql += " ORDER BY ts LIMIT ?"
            params.append(int(chunk_rows))
            with self._lock:
                table = self._con.sql(sql, params=params).to_arrow_table()
            if table.num_rows == 0:
                return
            yield _arrow_chunk(table)
            last_ts = int(table.column("ts")[-1].as_py())
            if end_ts is not None and last_ts >= int(end_ts):
                return
            cursor = last_ts + 1

    def query_resampled(
        self,
        symbol: str,
        tf_s: int,
        start_ts: int,
        end_ts: int,
        limit: int,
        anchor_s: int = 0,
    ) -> BarChunk:
        if tf_s <= 0:
            raise ValueError("tf_s must be positive")
        if not 1 <= int(limit) <= MAX_RESAMPLE_LIMIT:
            raise ValueError(f"limit must be in 1..{MAX_RESAMPLE_LIMIT}")
        meta = self.meta(symbol)
        if meta.timeframe_s <= 0 or tf_s % meta.timeframe_s != 0:
            raise ValueError(
                f"tf_s {tf_s} is not a multiple of base timeframe {meta.timeframe_s}"
            )
        path = self._require_path(symbol)
        sql = _RESAMPLE_SQL.format(source=_lit(str(path)))
        params: list[object] = [
            int(start_ts),
            int(end_ts),
            int(anchor_s),
            int(tf_s),
            int(tf_s),
            int(anchor_s),
            int(limit),
        ]
        with self._lock:
            table = self._con.sql(sql, params=params).to_arrow_table()
        if table.num_rows == 0:
            return BarChunk.empty()
        return _arrow_chunk(table)

    # ------------------------------------------------------------------ close
    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._con.close()
                self._closed = True

    def __enter__(self) -> ParquetStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
