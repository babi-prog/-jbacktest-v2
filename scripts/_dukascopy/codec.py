"""Pure Dukascopy bi5 decoding and M1 bar aggregation."""

from __future__ import annotations

import logging
import lzma
import struct
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import NamedTuple

RECORD_SIZE = 20
RECORD_FMT = ">3I2f"
MS_PER_MINUTE = 60_000
MS_PER_HOUR = 3_600_000
PRICE_DIVISOR = 1000.0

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


def build_hour_url(symbol: str, hour_utc: datetime) -> str:
    """Build the Dukascopy bi5 URL; the month path segment is 0-indexed."""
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


def iter_ticks(raw: bytes, hour_start_ms: int) -> Iterator[Tick]:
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
        yield Tick(
            ts_ms=hour_start_ms + offset_ms,
            ask=ask_raw / PRICE_DIVISOR,
            bid=bid_raw / PRICE_DIVISOR,
            ask_vol=float(ask_vol),
            bid_vol=float(bid_vol),
        )


def aggregate_ticks_to_m1(ticks: Iterable[Tick]) -> list[Bar]:
    """Aggregate ticks into sorted 1-minute bars in a single pass over ticks."""
    # bucket layout: [open_ts, open, close_ts, close, high, low, volume]
    buckets: dict[int, list[float | int]] = {}
    for tick in ticks:
        mid = (tick.ask + tick.bid) / 2.0
        bar_ts = (tick.ts_ms // MS_PER_MINUTE) * MS_PER_MINUTE
        volume = tick.ask_vol + tick.bid_vol
        acc = buckets.get(bar_ts)
        if acc is None:
            buckets[bar_ts] = [tick.ts_ms, mid, tick.ts_ms, mid, mid, mid, volume]
            continue
        if tick.ts_ms < int(acc[0]):
            acc[0] = tick.ts_ms
            acc[1] = mid
        if tick.ts_ms >= int(acc[2]):
            acc[2] = tick.ts_ms
            acc[3] = mid
        acc[4] = max(float(acc[4]), mid)
        acc[5] = min(float(acc[5]), mid)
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
