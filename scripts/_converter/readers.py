"""Staging readers for raw CSV and XLSX OHLCV files.

Both readers write typed-as-string staging parquet parts into a per-symbol
staging directory. All heavy lifting happens inside DuckDB (CSV) or
row-batched Arrow (XLSX) so memory stays bounded.
"""

from __future__ import annotations

import datetime as dt
import itertools
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import load_workbook

BATCH_ROWS = 100_000

# Positional column layouts used with --no-header.
POSITIONAL_COLUMNS: dict[int, tuple[str, ...]] = {
    5: ("time", "open", "high", "low", "close"),
    6: ("time", "open", "high", "low", "close", "volume"),
    7: ("date", "time", "open", "high", "low", "close", "volume"),
    8: ("date", "time", "open", "high", "low", "close", "volume", "extra"),
}


class ConverterError(RuntimeError):
    """Raised for invalid input or a failed conversion."""


@dataclass(frozen=True, slots=True)
class StagingPart:
    """One staging parquet part plus its resolved (sanitized) column names."""

    path: Path
    columns: tuple[str, ...]


def sql_str(value: str) -> str:
    """Quote a Python string as a DuckDB string literal."""
    return "'" + value.replace("'", "''") + "'"


def quote_ident(name: str) -> str:
    """Quote a column identifier for DuckDB."""
    return '"' + name.replace('"', '""') + '"'


def positional_columns(width: int) -> tuple[str, ...]:
    try:
        return POSITIONAL_COLUMNS[width]
    except KeyError as exc:
        allowed = ", ".join(str(k) for k in sorted(POSITIONAL_COLUMNS))
        raise ConverterError(
            f"cannot map headerless file with {width} columns (supported widths: {allowed})"
        ) from exc


def _sanitize_names(raw_names: list[str]) -> list[str]:
    """Strip/dedupe names and protect the internal ``_seq`` column."""
    used: set[str] = set()
    result: list[str] = []
    for index, raw in enumerate(raw_names):
        base = raw.strip() or f"column{index}"
        if base.lower() == "_seq":
            base = "_seq_col"
        name = base
        suffix = 1
        while name.lower() in used:
            suffix += 1
            name = f"{base}_{suffix}"
        used.add(name.lower())
        result.append(name)
    return result


def _cell_to_str(value: Any) -> str | None:
    """Convert an openpyxl cell value into a staging string."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return repr(value)
    return str(value)


def csv_to_staging(
    con: duckdb.DuckDBPyConnection,
    path: Path,
    staging_dir: Path,
    part_index: int,
    no_header: bool,
    seq_offset: int,
) -> StagingPart:
    """Stream one CSV file into a staging parquet part via DuckDB COPY."""
    source = sql_str(str(path))
    header = "false" if no_header else "true"
    described = con.execute(
        f"DESCRIBE SELECT * FROM read_csv({source}, all_varchar=true, header={header})"
    ).fetchall()
    if not described:
        raise ConverterError(f"{path}: no columns detected")
    raw_names = [str(row[0]) for row in described]
    if no_header:
        columns = positional_columns(len(raw_names))
        select = ", ".join(
            f"{quote_ident(raw)} AS {quote_ident(canon)}"
            for raw, canon in zip(raw_names, columns, strict=True)
        )
    else:
        names = _sanitize_names(raw_names)
        columns = tuple(names)
        select = ", ".join(
            quote_ident(raw)
            if raw == canon
            else f"{quote_ident(raw)} AS {quote_ident(canon)}"
            for raw, canon in zip(raw_names, names, strict=True)
        )
    out = staging_dir / f"part_{part_index}.parquet"
    sql = (
        f"COPY (SELECT (row_number() OVER ())::BIGINT + CAST({int(seq_offset)} AS BIGINT) "
        f"AS _seq, {select} "
        f"FROM read_csv({source}, all_varchar=true, header={header})) "
        f"TO {sql_str(str(out))} (FORMAT parquet, COMPRESSION zstd)"
    )
    con.execute(sql)
    return StagingPart(path=out, columns=columns)


def xlsx_to_staging(
    path: Path,
    staging_dir: Path,
    part_index: int,
    no_header: bool,
    seq_offset: int,
) -> list[StagingPart]:
    """Read the first worksheet in 100k-row batches into staging parquet parts."""
    workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    parts: list[StagingPart] = []
    try:
        if not workbook.worksheets:
            raise ConverterError(f"{path}: workbook has no worksheets")
        row_iter = workbook.worksheets[0].iter_rows(values_only=True)
        first = next(row_iter, None)
        if first is None:
            raise ConverterError(f"{path}: worksheet is empty")
        if no_header:
            names = list(positional_columns(len(first)))
            rows: Any = itertools.chain([first], row_iter)
        else:
            raw = [(_cell_to_str(cell) or "") for cell in first]
            names = _sanitize_names(raw)
            rows = row_iter
        if not names:
            raise ConverterError(f"{path}: no columns detected")
        columns: list[list[str | None]] = [[] for _ in names]
        seq = int(seq_offset)
        batch_no = 0
        for row in rows:
            for idx in range(len(names)):
                value = row[idx] if idx < len(row) else None
                columns[idx].append(_cell_to_str(value))
            if len(columns[0]) >= BATCH_ROWS:
                parts.append(
                    _write_xlsx_batch(staging_dir, part_index + batch_no, seq, names, columns)
                )
                seq += len(columns[0])
                batch_no += 1
                columns = [[] for _ in names]
        if columns and columns[0]:
            parts.append(
                _write_xlsx_batch(staging_dir, part_index + batch_no, seq, names, columns)
            )
    finally:
        workbook.close()
    return parts


def _write_xlsx_batch(
    staging_dir: Path,
    index: int,
    seq: int,
    names: list[str],
    columns: list[list[str | None]],
) -> StagingPart:
    count = len(columns[0])
    arrays: dict[str, pa.Array] = {
        "_seq": pa.array(np.arange(seq, seq + count, dtype=np.int64)),
    }
    for name, values in zip(names, columns, strict=True):
        arrays[name] = pa.array(values, type=pa.string())
    out = staging_dir / f"part_{index}.parquet"
    pq.write_table(pa.table(arrays), out, compression="zstd")
    return StagingPart(path=out, columns=tuple(names))


def open_converter_connection(tmp_dir: Path) -> duckdb.DuckDBPyConnection:
    """Open the single converter connection with the documented DuckDB limits."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone='UTC'")
    con.execute("SET memory_limit='1GB'")
    con.execute("SET threads=2")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory={sql_str(str(tmp_dir))}")
    return con


def stage_files(
    con: duckdb.DuckDBPyConnection,
    files: list[Path],
    staging_dir: Path,
    no_header: bool,
) -> list[StagingPart]:
    """Stage every input file, assigning globally increasing ``_seq`` values."""
    parts: list[StagingPart] = []
    seq = 0
    # Single-threaded CSV staging keeps row_number() in physical file order,
    # which makes "keep last duplicate in file order" deterministic.
    con.execute("SET threads=1")
    try:
        for path in files:
            index = len(parts)
            if path.suffix.lower() == ".csv":
                produced = [csv_to_staging(con, path, staging_dir, index, no_header, seq)]
            else:
                produced = xlsx_to_staging(path, staging_dir, index, no_header, seq)
            for part in produced:
                seq += _parquet_rows(con, part.path)
                parts.append(part)
    finally:
        con.execute("SET threads=2")
    return parts


def _parquet_rows(con: duckdb.DuckDBPyConnection, path: Path) -> int:
    source = sql_str(str(path))
    return int(con.execute(f"SELECT count(*) FROM read_parquet({source})").fetchone()[0])
