"""Validation SQL over staged rows plus the ValidationReport record."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any

import duckdb

from scripts._converter.readers import sql_str

GAP_MULTIPLIER = 5
MAX_REPORTED_GAPS = 20

# Fri 22:00 UTC -> Sun 22:00 UTC (DuckDB: Sunday=0, Friday=5, Saturday=6).
WEEKEND_WINDOW_SQL = (
    "(dayofweek(to_timestamp(prev_ts)) = 5 AND hour(to_timestamp(prev_ts)) >= 22 "
    "OR dayofweek(to_timestamp(prev_ts)) = 6 "
    "OR (dayofweek(to_timestamp(prev_ts)) = 0 AND hour(to_timestamp(prev_ts)) < 22) "
    "OR (dayofweek(to_timestamp(prev_ts)) = 5 AND dayofweek(to_timestamp(ts)) = 0 "
    "AND hour(to_timestamp(ts)) >= 22))"
)


@dataclass(slots=True)
class GapInfo:
    prev_ts: int
    ts: int
    gap_s: int


@dataclass(slots=True)
class ValidationReport:
    symbol: str
    source_tz: str
    timeframe_s: int
    max_drop_ratio: float
    force: bool
    total_rows: int = 0
    rows_out: int = 0
    dropped_bad_timestamp: int = 0
    dropped_null_ohlc: int = 0
    dropped_nonpositive_price: int = 0
    dropped_inconsistent_bar: int = 0
    dropped_duplicate_ts: int = 0
    negative_volume_repaired: int = 0
    drop_ratio: float = 0.0
    median_delta_s: float | None = None
    timeframe_ok: bool = False
    first_ts: int | None = None
    last_ts: int | None = None
    max_single_bar_range: float | None = None
    gap_count: int = 0
    largest_gaps: list[GapInfo] = field(default_factory=list)
    ambiguous_local_times: int = 0
    nonexistent_local_times: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @property
    def dropped_total(self) -> int:
        return (
            self.dropped_bad_timestamp
            + self.dropped_null_ohlc
            + self.dropped_nonpositive_price
            + self.dropped_inconsistent_bar
            + self.dropped_duplicate_ts
        )


@dataclass(slots=True)
class ValidationOutcome:
    report: ValidationReport
    ok: bool


def create_norm_view(con: duckdb.DuckDBPyConnection, norm_sql: str) -> None:
    """Install the normalized staging view ``_norm`` for validation."""
    con.execute(f"CREATE OR REPLACE TEMP VIEW _norm AS {norm_sql}")


def _create_views(con: duckdb.DuckDBPyConnection, source_tz: str) -> None:
    _create_flag_views(con, source_tz)
    _materialize_clean(con)


def _create_flag_views(con: duckdb.DuckDBPyConnection, source_tz: str) -> None:
    con.execute(
        """
        CREATE OR REPLACE TEMP VIEW _flags AS
        SELECT _seq, ts_local, o, h, l, c, v,
          CASE
            WHEN ts_local IS NULL THEN 'bad_ts'
            WHEN o IS NULL OR h IS NULL OR l IS NULL OR c IS NULL THEN 'null_ohlc'
            WHEN o <= 0 OR h <= 0 OR l <= 0 OR c <= 0 THEN 'nonpositive'
            WHEN h < l OR h < greatest(o, c) OR l > least(o, c) THEN 'inconsistent'
            ELSE 'ok'
          END AS category,
          coalesce(v < 0, false) AS negative_volume
        FROM _norm
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW _valid AS
        SELECT _seq, ts_local AT TIME ZONE {sql_str(source_tz)} AS ts,
               o, h, l, c, greatest(coalesce(v, 0.0), 0.0) AS v
        FROM _flags
        WHERE category = 'ok'
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TEMP VIEW _dedup AS
        SELECT _seq, ts, o, h, l, c, v FROM (
          SELECT *, row_number() OVER (PARTITION BY ts ORDER BY _seq DESC) AS rn
          FROM _valid
        ) WHERE rn = 1
        """
    )


def _materialize_clean(con: duckdb.DuckDBPyConnection) -> None:
    # Materialize the final bars with NOT NULL constraints so the parquet
    # footer records the exact required schema and later passes are cheap.
    con.execute("DROP TABLE IF EXISTS _clean")
    con.execute(
        """
        CREATE TEMP TABLE _clean (
          ts TIMESTAMPTZ NOT NULL,
          open DOUBLE NOT NULL,
          high DOUBLE NOT NULL,
          low DOUBLE NOT NULL,
          close DOUBLE NOT NULL,
          volume DOUBLE NOT NULL
        )
        """
    )
    con.execute(
        """
        INSERT INTO _clean
        SELECT ts, o AS open, h AS high, l AS low, c AS close, v AS volume
        FROM _dedup
        ORDER BY ts
        """
    )


def _gap_query(is_crypto: bool) -> str:
    where = "gap_s > CAST(? AS BIGINT)"
    if not is_crypto:
        where += f" AND NOT {WEEKEND_WINDOW_SQL}"
    return f"""
        WITH d AS (
          SELECT epoch(ts)::BIGINT AS ts,
                 lag(epoch(ts)::BIGINT) OVER (ORDER BY ts) AS prev_ts
          FROM _clean
        ), g AS (
          SELECT prev_ts, ts, ts - prev_ts AS gap_s FROM d WHERE prev_ts IS NOT NULL
        )
        SELECT prev_ts, ts, gap_s FROM g WHERE {where}
    """


def _collect_stats(
    con: duckdb.DuckDBPyConnection, report: ValidationReport
) -> tuple[float | None, list[GapInfo], int]:
    row = con.execute(
        "SELECT count(*), epoch(min(ts)), epoch(max(ts)), max(high - low) FROM _clean"
    ).fetchone()
    report.rows_out = int(row[0])
    report.first_ts = int(row[1]) if row[1] is not None else None
    report.last_ts = int(row[2]) if row[2] is not None else None
    report.max_single_bar_range = float(row[3]) if row[3] is not None else None
    median_row = con.execute(
        """
        SELECT median(delta) FROM (
          SELECT epoch(ts) - lag(epoch(ts)) OVER (ORDER BY ts) AS delta FROM _clean
        ) WHERE delta IS NOT NULL
        """
    ).fetchone()
    median = float(median_row[0]) if median_row[0] is not None else None
    gap_sql = _gap_query(report.symbol.upper().startswith("BTC"))
    threshold = GAP_MULTIPLIER * report.timeframe_s
    gap_count = con.execute(f"SELECT count(*) FROM ({gap_sql})", [threshold]).fetchone()[0]
    rows = con.execute(
        f"{gap_sql} ORDER BY gap_s DESC, ts ASC LIMIT {MAX_REPORTED_GAPS}", [threshold]
    ).fetchall()
    gaps = [GapInfo(prev_ts=int(a), ts=int(b), gap_s=int(c)) for a, b, c in rows]
    return median, gaps, int(gap_count)


def _collect_counts(con: duckdb.DuckDBPyConnection, report: ValidationReport) -> None:
    row = con.execute(
        """
        SELECT count(*),
          count(*) FILTER (WHERE category = 'bad_ts'),
          count(*) FILTER (WHERE category = 'null_ohlc'),
          count(*) FILTER (WHERE category = 'nonpositive'),
          count(*) FILTER (WHERE category = 'inconsistent'),
          count(*) FILTER (WHERE category = 'ok' AND negative_volume)
        FROM _flags
        """
    ).fetchone()
    report.total_rows = int(row[0])
    report.dropped_bad_timestamp = int(row[1])
    report.dropped_null_ohlc = int(row[2])
    report.dropped_nonpositive_price = int(row[3])
    report.dropped_inconsistent_bar = int(row[4])
    report.negative_volume_repaired = int(row[5])
    duplicates = con.execute("SELECT count(*) - count(DISTINCT ts) FROM _valid").fetchone()[0]
    report.dropped_duplicate_ts = int(duplicates)


def _decide(report: ValidationReport, force: bool) -> bool:
    if report.total_rows > 0:
        report.drop_ratio = (report.total_rows - report.rows_out) / report.total_rows
    if report.rows_out <= 1:
        report.timeframe_ok = True
        report.warnings.append("fewer than 2 valid bars; timeframe not verifiable")
    else:
        median = report.median_delta_s
        report.timeframe_ok = median is not None and median == float(report.timeframe_s)
        if not report.timeframe_ok:
            report.warnings.append(
                f"median bar delta {median}s does not match expected "
                f"timeframe {report.timeframe_s}s"
            )
    if report.rows_out == 0:
        report.warnings.append("no valid bars remain after validation")
    if report.drop_ratio > report.max_drop_ratio:
        report.warnings.append(
            f"drop ratio {report.drop_ratio:.6f} exceeds "
            f"max_drop_ratio {report.max_drop_ratio}"
        )
    ok = report.rows_out > 0 and report.timeframe_ok and report.drop_ratio <= report.max_drop_ratio
    if not ok and force and report.rows_out > 0:
        report.warnings.append("--force: continuing despite validation failure")
        ok = True
    return ok


def run_validation(
    con: duckdb.DuckDBPyConnection,
    *,
    symbol: str,
    source_tz: str,
    timeframe_s: int,
    max_drop_ratio: float,
    force: bool,
    is_crypto: bool = False,
) -> ValidationOutcome:
    """Run all validation SQL and build the report. Never repairs prices."""
    report = ValidationReport(
        symbol=symbol,
        source_tz=source_tz,
        timeframe_s=timeframe_s,
        max_drop_ratio=float(max_drop_ratio),
        force=bool(force),
    )
    _create_views(con, source_tz)
    _collect_counts(con, report)
    median, gaps, gap_count = _collect_stats(con, report)
    report.median_delta_s = median
    report.largest_gaps = gaps
    report.gap_count = gap_count
    ok = _decide(report, force)
    return ValidationOutcome(report=report, ok=ok)
