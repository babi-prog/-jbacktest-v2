"""Pure Dukascopy bi5 decoding and M1 bar aggregation."""

from __future__ import annotations

import logging
import lzma
import re
import struct
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import NamedTuple

RECORD_SIZE = 20
RECORD_FMT = ">3I2f"
MS_PER_MINUTE = 60_000
MS_PER_HOUR = 3_600_000
PRICE_DIVISORS: dict[str, float] = {"XAUUSD": 1000.0}
PRICE_DIVISOR = PRICE_DIVISORS["XAUUSD"]
SYMBOL_RE = re.compile(r"^[A-Za-z0-9_-]+$")

DATA_URL_TEMPLATE = (
    "https://datafeed.dukascopy.com/datafeed/{symbol}/{year:04d}/{month:02d}/"
    "{day:02d}/{hour:02d}h_ticks.bi5"
)

LOGGER = logging.getLogger(__name__)


class Tick(NamedTuple):
    ts_ms: int
    ask: float
    bid: float
    ask_vol: float
    bid_vol: float


class Bar(NamedTuple):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float


def validate_symbol(symbol: str) -> str:
    """Validate symbol syntax and restrict it to a known price divisor mapping."""
    if not SYMBOL_RE.fullmatch(symbol):
        raise ValueError(f"invalid symbol: {symbol!r}")
    if symbol not in PRICE_DIVISORS:
        raise ValueError(f"unsupported symbol: {symbol!r}")
    return symbol


def price_divisor_for(symbol: str) -> float:
    """Return the Dukascopy price divisor for a supported symbol."""
    return PRICE_DIVISORS[validate_symbol(symbol)]


def build_hour_url(symbol: str, hour_utc: datetime) -> str:
    """Build the Dukascopy bi5 URL; the month path segment is 0-indexed."""
    validate_symbol(symbol)
    if hour_utc.tzinfo is not None:
        hour_utc = hour_utc.astimezone(UTC)
    return DATA_URL_TEMPLATE.format(
        symbol=symbol,
        year=hour_utc.year,
        month=hour_utc.month - 1,
        day=hour_utc.day,
        hour=hour_utc.hour,
    )


def decompress_bi5(payload: bytes) -> bytes:
    """Decompress an LZMA bi5 payload; empty input yields empty bytes."""
    if not payload:
        return b""
    try:
        return lzma.decompress(payload, format=lzma.FORMAT_ALONE)
    except lzma.LZMAError as exc:
        raise ValueError(f"corrupt LZMA bi5 payload: {exc}") from exc


def iter_ticks(
    raw: bytes, hour_start_ms: int, divisor: float = PRICE_DIVISOR
) -> Iterator[Tick]:
    """Yield scaled ticks in input order from raw bi5 records."""
    if len(raw) % RECORD_SIZE != 0:
        LOGGER.error(
            "bad tick payload length=%d (not a multiple of %d)", len(raw), RECORD_SIZE
        )
        raise ValueError(
            f"tick payload length {len(raw)} is not a multiple of {RECORD_SIZE}"
        )
    for offset_ms, ask_raw, bid_raw, ask_vol, bid_vol in struct.iter_unpack(
        RECORD_FMT, raw
    ):
        if offset_ms >= MS_PER_HOUR or ask_raw < bid_raw or bid_raw == 0:
            raise ValueError(
                f"implausible tick offset_ms={offset_ms} "
                f"ask_raw={ask_raw} bid_raw={bid_raw}"
            )
        yield Tick(
            ts_ms=hour_start_ms + offset_ms,
            ask=ask_raw / divisor,
            bid=bid_raw / divisor,
            ask_vol=float(ask_vol),
            bid_vol=float(bid_vol),
        )


def aggregate_ticks_to_m1(ticks: Iterable[Tick]) -> list[Bar]:
    """Aggregate ticks into sorted 1-minute bars in a single pass over ticks."""
    # bucket layout: [open_ts, open, close_ts, close, high, low, volume]
    buckets: dict[int, list[float | int]] = {}
    for tick in ticks:
        price = tick.bid
        bar_ts = (tick.ts_ms // MS_PER_MINUTE) * MS_PER_MINUTE
        volume = tick.ask_vol + tick.bid_vol
        acc = buckets.get(bar_ts)
        if acc is None:
            buckets[bar_ts] = [tick.ts_ms, price, tick.ts_ms, price, price, price, volume]
            continue
        if tick.ts_ms < int(acc[0]):
            acc[0] = tick.ts_ms
            acc[1] = price
        if tick.ts_ms >= int(acc[2]):
            acc[2] = tick.ts_ms
            acc[3] = price
        acc[4] = max(float(acc[4]), price)
        acc[5] = min(float(acc[5]), price)
        acc[6] = float(acc[6]) + volume
    return [
        Bar(
            ts=ts,
            open=float(acc[1]),
            high=float(acc[4]),
            low=float(acc[5]),
            close=float(acc[3]),
            volume=float(acc[6]),
        )
        for ts, acc in sorted(buckets.items())
    ]
