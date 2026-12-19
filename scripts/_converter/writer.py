"""Final parquet writer and JSON sidecar helpers."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from backend.store.schema import CONVERTER_VERSION
from scripts._converter.readers import sql_str
from scripts._converter.validate import ValidationReport

ROW_GROUP_SIZE = 122_880


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _write_parquet(con: duckdb.DuckDBPyConnection, tmp: Path, final: Path) -> None:
    if tmp.exists():
        tmp.unlink()
    sql = (
        "COPY (SELECT ts, open, high, low, close, volume FROM _clean ORDER BY ts) "
        f"TO {sql_str(str(tmp))} "
        f"(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE {ROW_GROUP_SIZE})"
    )
    con.execute(sql)
    os.replace(tmp, final)


def write_symbol_parquet(
    con: duckdb.DuckDBPyConnection,
    *,
    out_dir: Path,
    symbol: str,
    timeframe_s: int,
    source_tz: str,
    report: ValidationReport,
) -> Path:
    """Write ``{symbol}.parquet`` atomically plus ``.meta.json`` / ``.report.json``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / f"{symbol}.parquet"
    tmp = out_dir / f"{symbol}.parquet.tmp"
    _write_parquet(con, tmp, final)
    row = con.execute(
        "SELECT count(*), epoch(min(ts))::BIGINT, epoch(max(ts))::BIGINT FROM _clean"
    ).fetchone()
    rows, first_ts, last_ts = int(row[0]), int(row[1]), int(row[2])
    meta: dict[str, Any] = {
        "symbol": symbol,
        "timeframe_s": int(timeframe_s),
        "rows": rows,
        "first_ts": first_ts,
        "last_ts": last_ts,
        "source_tz": source_tz,
        "converter_version": CONVERTER_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
    }
    write_json_atomic(out_dir / f"{symbol}.meta.json", meta)
    write_json_atomic(out_dir / f"{symbol}.report.json", report.to_dict())
    return final
