"""Column alias resolution, timestamp parsing and source-timezone helpers."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import duckdb

from scripts._converter.readers import ConverterError, StagingPart, quote_ident, sql_str

TIMESTAMP_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%Y%m%d %H%M%S",
    "%Y%m%d%H%M%S",
    "%Y%m%d",
)

EXCEL_EPOCH = "TIMESTAMP '1899-12-30'"
EXCEL_MAX_SERIAL = 2_958_465

OPEN_ALIASES = ("open", "o")
HIGH_ALIASES = ("high", "h")
LOW_ALIASES = ("low", "l")
CLOSE_ALIASES = ("close", "c")
VOLUME_ALIASES = ("volume", "vol", "tickvol", "tick_volume", "v")
DATETIME_ALIASES = ("datetime", "timestamp", "date_time")


@dataclass(frozen=True, slots=True)
class SourceZone:
    """Resolved source timezone and whether it ever observes DST."""

    name: str
    observes_dst: bool


def resolve_source_zone(name: str) -> SourceZone:
    """Validate an IANA timezone name (fixed-offset zones like Etc/GMT-2 allowed)."""
    key = name.strip()
    if not key:
        raise ConverterError("--source-tz must not be empty")
    try:
        zone = ZoneInfo(key)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConverterError(
            f"unknown --source-tz {key!r}; use an IANA name such as UTC or Etc/GMT-2"
        ) from exc
    offsets = {
        dt.datetime(2024, month, 15, 12, tzinfo=zone).utcoffset() for month in range(1, 13)
    }
    return SourceZone(name=key, observes_dst=len(offsets) > 1)


def _find_column(lower: dict[str, str], aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        if alias in lower:
            return lower[alias]
    return None


def _parse_ts_expr(
    expr: str, serial_expr: str | None = None, serial_guard: str | None = None
) -> str:
    """Build the COALESCE expression turning a staged varchar into a naive timestamp."""
    formats = ", ".join(sql_str(fmt) for fmt in TIMESTAMP_FORMATS)
    serial = serial_expr if serial_expr is not None else f"TRY_CAST({expr} AS DOUBLE)"
    guard = (
        serial_guard
        if serial_guard is not None
        else f"{serial} BETWEEN 1 AND {EXCEL_MAX_SERIAL}"
    )
    return (
        f"COALESCE("
        f"try_strptime({expr}, [{formats}]), "
        f"TRY_CAST({expr} AS TIMESTAMP), "
        f"CASE WHEN {guard} "
        f"THEN {EXCEL_EPOCH} + round({serial} * 86400) * INTERVAL 1 SECOND END)"
    )


def _timestamp_sql(lower: dict[str, str], part: StagingPart) -> str:
    dt_col = _find_column(lower, DATETIME_ALIASES)
    date_col = lower.get("date")
    time_col = lower.get("time")
    if dt_col is not None:
        return _parse_ts_expr(quote_ident(dt_col))
    if date_col is not None and time_col is not None and date_col != time_col:
        combined = (
            f"trim(CAST({quote_ident(date_col)} AS VARCHAR)) || ' ' || "
            f"trim(CAST({quote_ident(time_col)} AS VARCHAR))"
        )
        d_num = f"TRY_CAST({quote_ident(date_col)} AS DOUBLE)"
        t_num = f"TRY_CAST({quote_ident(time_col)} AS DOUBLE)"
        serial = f"({d_num} + {t_num})"
        guard = (
            f"{d_num} BETWEEN 1 AND {EXCEL_MAX_SERIAL} "
            f"AND {t_num} >= 0 AND {t_num} < 1"
        )
        return _parse_ts_expr(combined, serial_expr=serial, serial_guard=guard)
    if time_col is not None:
        return _parse_ts_expr(quote_ident(time_col))
    if date_col is not None:
        return _parse_ts_expr(quote_ident(date_col))
    raise ConverterError(
        f"{part.path.name}: missing required time column "
        f"(time|date|datetime|timestamp or date+time); staged columns: {list(part.columns)}"
    )


def build_part_select(part: StagingPart) -> str:
    """Build the normalized SELECT for one staging part."""
    lower = {col.strip().lower(): col for col in part.columns}
    o_col = _find_column(lower, OPEN_ALIASES)
    h_col = _find_column(lower, HIGH_ALIASES)
    l_col = _find_column(lower, LOW_ALIASES)
    c_col = _find_column(lower, CLOSE_ALIASES)
    v_col = _find_column(lower, VOLUME_ALIASES)
    missing = [
        label
        for label, col in (
            ("open", o_col),
            ("high", h_col),
            ("low", l_col),
            ("close", c_col),
        )
        if col is None
    ]
    if missing:
        raise ConverterError(
            f"{part.path.name}: missing required column(s): {', '.join(missing)}; "
            f"staged columns: {list(part.columns)}"
        )
    ts_sql = _timestamp_sql(lower, part)
    vol_sql = (
        f"COALESCE(TRY_CAST({quote_ident(v_col)} AS DOUBLE), 0.0)"
        if v_col is not None
        else "CAST(0.0 AS DOUBLE)"
    )
    return (
        f"SELECT _seq, {ts_sql} AS ts_local, "
        f"TRY_CAST({quote_ident(o_col)} AS DOUBLE) AS o, "
        f"TRY_CAST({quote_ident(h_col)} AS DOUBLE) AS h, "
        f"TRY_CAST({quote_ident(l_col)} AS DOUBLE) AS l, "
        f"TRY_CAST({quote_ident(c_col)} AS DOUBLE) AS c, "
        f"{vol_sql} AS v "
        f"FROM read_parquet({sql_str(str(part.path))})"
    )


def build_norm_sql(parts: list[StagingPart]) -> str:
    """UNION ALL the normalized selects of all staged parts (file order via _seq)."""
    if not parts:
        raise ConverterError("no staged parts to normalize")
    selects = [build_part_select(part) for part in parts]
    return "\nUNION ALL\n".join(selects)


def count_dst_anomalies(con: duckdb.DuckDBPyConnection, zone: SourceZone) -> tuple[int, int]:
    """Count rows falling on ambiguous/non-existent local times (DST zones only)."""
    if not zone.observes_dst:
        return 0, 0
    tz = ZoneInfo(zone.name)
    ambiguous = 0
    nonexistent = 0
    result = con.execute(
        "SELECT ts_local, count(*) FROM _norm WHERE ts_local IS NOT NULL GROUP BY ts_local"
    )
    while True:
        rows = result.fetchmany(50_000)
        if not rows:
            break
        for naive, count in rows:
            count = int(count)
            fold0 = naive.replace(tzinfo=tz, fold=0)
            roundtrip = fold0.astimezone(dt.UTC).astimezone(tz).replace(tzinfo=None)
            if roundtrip != naive:
                nonexistent += count
                continue
            fold1 = naive.replace(tzinfo=tz, fold=1)
            if fold0.utcoffset() != fold1.utcoffset():
                ambiguous += count
    return ambiguous, nonexistent
