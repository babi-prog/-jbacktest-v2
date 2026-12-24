"""Dukascopy XAUUSD bi5 tick fetcher that writes 1-minute OHLCV parquet files.

Bar-construction contract (Section 2 of the phase brief):
- bi5 payloads are LZMA (FORMAT_ALONE) streams of 20-byte big-endian records
  ``">3I2f"`` -> (time_ms_offset, ask_raw, bid_raw, ask_vol, bid_vol).
- ``ask = ask_raw / divisor``, ``bid = bid_raw / divisor``, tick timestamp is
  ``hour_start_ms + time_ms_offset`` (int epoch ms UTC).
- Bars are built from ``bid = bid_raw / divisor`` keyed by
  ``(tick_ts_ms // 60_000) * 60_000``: open = first bid in time order,
  close = last bid, high = max, low = min, volume = sum(ask_vol + bid_vol).
  Divisors are restricted to the validated symbol mapping (XAUUSD -> 1000.0).
- Empty minutes are never emitted (no forward fill). Output ``ts`` is strictly
  ascending and unique, and bars are written atomically via ``.tmp`` +
  ``os.replace``. Existing final files are skipped.

Pre-flight findings from ``scripts/convert_raw_to_parquet.py`` and
``scripts/_converter/writer.py`` (the existing script wins on conflicts with
the Section 2 defaults):
- Output pattern/granularity: ONE unified file ``{out_dir}/{SYMBOL}.parquet``
  (no monthly/daily partitions), default ``output/data/{SYMBOL}.parquet``,
  staged at ``{SYMBOL}.parquet.tmp`` and published with ``os.replace``.
- Compression / row groups: ZSTD, ``ROW_GROUP_SIZE = 122_880`` rows.
- Columns / dtypes: ``ts TIMESTAMPTZ`` (Arrow ``timestamp[us, tz=UTC]`` NOT NULL),
  then ``open, high, low, close, volume`` as ``DOUBLE`` NOT NULL, in that order.
  ``ParquetStore`` reads ``epoch(ts)::BIGINT`` from the TIMESTAMPTZ column, so
  the ``ts: int64`` wording in the brief is adapted to the actual store schema.
- Sort invariants: strictly ascending, unique ``ts`` checked before each write.
"""

from __future__ import annotations

import argparse
import asyncio
import calendar
import logging
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

# Allow running this file directly (python scripts/fetch_dukascopy.py).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts._dukascopy.codec import (  # noqa: E402
    MS_PER_HOUR,
    MS_PER_MINUTE,
    PRICE_DIVISOR,
    RECORD_FMT,
    RECORD_SIZE,
    Bar,
    Tick,
    aggregate_ticks_to_m1,
    build_hour_url,
    decompress_bi5,
    iter_ticks,
    validate_symbol,
)
from scripts._dukascopy.net import (  # noqa: E402
    BACKOFF_BASE_S,
    BACKOFF_CAP_S,
    MAX_ATTEMPTS,
    USER_AGENT,
    fetch_day_bars,
    fetch_hour,
)
from scripts._dukascopy.writer import (  # noqa: E402
    PARQUET_SCHEMA,
    ROW_GROUP_SIZE,
    MonthParquetWriter,
)

DEFAULT_CONCURRENCY = 10
MAX_CONCURRENCY = 10
REQUEST_TIMEOUT_S = 20.0
DEFAULT_OUTPUT_DIR = Path("output/data")

__all__ = [
    "BACKOFF_BASE_S",
    "BACKOFF_CAP_S",
    "DEFAULT_CONCURRENCY",
    "DEFAULT_OUTPUT_DIR",
    "MAX_ATTEMPTS",
    "MAX_CONCURRENCY",
    "MS_PER_HOUR",
    "MS_PER_MINUTE",
    "PARQUET_SCHEMA",
    "PRICE_DIVISOR",
    "RECORD_FMT",
    "RECORD_SIZE",
    "REQUEST_TIMEOUT_S",
    "ROW_GROUP_SIZE",
    "USER_AGENT",
    "Bar",
    "MonthParquetWriter",
    "Tick",
    "aggregate_ticks_to_m1",
    "build_hour_url",
    "decompress_bi5",
    "fetch_day_bars",
    "fetch_hour",
    "iter_ticks",
    "parse_args",
    "run",
    "validate_symbol",
]

LOGGER = logging.getLogger(__name__)


# ------------------------------------------------------------ orchestration
def _month_starts(start: date, end: date) -> list[date]:
    months: list[date] = []
    current = date(start.year, start.month, 1)
    while current < end:
        months.append(current)
        current = date(
            current.year + (1 if current.month == 12 else 0), (current.month % 12) + 1, 1
        )
    return months


def _month_days(month_start: date, start: date, end: date) -> list[date]:
    last_day = calendar.monthrange(month_start.year, month_start.month)[1]
    return [
        day
        for offset in range(last_day)
        if start <= (day := month_start + timedelta(days=offset)) < end
    ]


def _log_dry_run(symbol: str, start: date, end: date) -> None:
    count = 0
    day = start
    while day < end:
        midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
        for hour in range(24):
            LOGGER.info("dry-run %s", build_hour_url(symbol, midnight + timedelta(hours=hour)))
            count += 1
        day += timedelta(days=1)
    print(f"dry-run: {count} URLs for {symbol} {start}..{end}")


def _clamp_concurrency(value: int) -> int:
    if 1 <= value <= MAX_CONCURRENCY:
        return value
    clamped = max(1, min(MAX_CONCURRENCY, value))
    LOGGER.warning(
        "--concurrency %d outside [1, %d]; clamped to %d", value, MAX_CONCURRENCY, clamped
    )
    return clamped


async def _run(args: argparse.Namespace) -> int:
    symbol = validate_symbol(str(args.symbol))
    start = args.start if isinstance(args.start, date) else date.fromisoformat(args.start)
    end = args.end if isinstance(args.end, date) else date.fromisoformat(args.end)
    if not start < end:
        raise ValueError("--start must be before --end")
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    months = _month_starts(start, end)
    if args.dry_run:
        _log_dry_run(symbol, start, end)
        return 0

    if (output_dir / f"{symbol}.parquet").exists():
        print(
            f"summary: months_written=0 months_skipped={len(months)} "
            "hours_404=0 hours_failed=0 (existing parquet skipped)"
        )
        return 0

    concurrency = _clamp_concurrency(int(args.concurrency))
    failures: list[str] = []
    not_found: list[str] = []
    writer = MonthParquetWriter(output_dir, symbol)
    sem = asyncio.Semaphore(concurrency)
    days_written = 0
    timeout = httpx.Timeout(REQUEST_TIMEOUT_S)
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=False,
        ) as client:
            for month_start in months:
                for day in _month_days(month_start, start, end):
                    day_utc = datetime(day.year, day.month, day.day, tzinfo=UTC)
                    bars = await fetch_day_bars(
                        client, sem, symbol, day_utc, failures=failures, not_found=not_found
                    )
                    writer.write_day(bars)
                    days_written += 1
            if failures:
                raise RuntimeError(
                    f"{len(failures)} hour(s) failed for {symbol}; "
                    "aborting without publishing parquet"
                )
            writer.close()
    except Exception:
        writer.abort()
        raise

    print(
        f"summary: months_written={len(months)} months_skipped=0 "
        f"hours_404={len(not_found)} hours_failed={len(failures)} "
        f"days={days_written} -> {writer.final_path}"
    )
    return 0


async def run(args: argparse.Namespace) -> int:
    """Orchestrate the fetch run. Returns 0 ok, 1 fatal (failed hours abort)."""
    try:
        return await _run(args)
    except Exception:
        LOGGER.exception("fatal fetch error")
        return 1


# --------------------------------------------------------------------- CLI
def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}; expected YYYY-MM-DD"
        ) from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch Dukascopy bi5 ticks into M1 parquet.")
    parser.add_argument("--symbol", default="XAUUSD")
    parser.add_argument("--start", required=True, type=_iso_date, help="YYYY-MM-DD inclusive")
    parser.add_argument("--end", required=True, type=_iso_date, help="YYYY-MM-DD exclusive")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        validate_symbol(str(args.symbol))
    except ValueError as exc:
        parser.error(str(exc))
    if not args.start < args.end:
        parser.error("--start must be before --end")
    if args.concurrency < 1 or args.concurrency > MAX_CONCURRENCY:
        clamped = max(1, min(MAX_CONCURRENCY, args.concurrency))
        print(
            f"warning: --concurrency {args.concurrency} clamped to {clamped}",
            file=sys.stderr,
        )
        args.concurrency = clamped
    level = getattr(logging, str(args.log_level).upper(), None)
    if not isinstance(level, int):
        parser.error(f"invalid --log-level {args.log_level!r}")
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(message)s")
    return args


if __name__ == "__main__":
    sys.exit(asyncio.run(run(parse_args())))
