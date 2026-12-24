"""Offline unit tests for the Dukascopy bi5 tick fetcher (Phase 1)."""

from __future__ import annotations

import asyncio
import lzma
import struct
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest

from scripts import fetch_dukascopy as fetch_mod
from scripts.fetch_dukascopy import (
    aggregate_ticks_to_m1,
    build_hour_url,
    decompress_bi5,
    fetch_hour,
    iter_ticks,
    validate_symbol,
)

HOUR_URL = "https://example.invalid/datafeed/XAUUSD/2024/00/01/00h_ticks.bi5"
HOUR_START_MS = 1_704_103_200_000  # 2024-01-01 14:00 UTC


def make_record(
    offset_ms: int, ask_raw: int, bid_raw: int, ask_vol: float, bid_vol: float
) -> bytes:
    return struct.pack(">3I2f", offset_ms, ask_raw, bid_raw, ask_vol, bid_vol)


def make_bi5(records: list[bytes]) -> bytes:
    return lzma.compress(b"".join(records), format=lzma.FORMAT_ALONE)


def _run_fetch_hour(
    handler: Callable[[httpx.Request, int], httpx.Response],
) -> tuple[bytes | None, int]:
    calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return handler(request, calls)

    async def scenario() -> bytes | None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await fetch_hour(client, asyncio.Semaphore(10), HOUR_URL)

    return asyncio.run(scenario()), calls


def _tick_record(offset_ms: int, mid_raw: int, ask_vol: float = 1.0, bid_vol: float = 1.0) -> bytes:
    return make_record(offset_ms, mid_raw, mid_raw, ask_vol, bid_vol)


# ------------------------------------------------------------------ helpers
@pytest.mark.parametrize(
    "symbol", ["../XAUUSD", "a/b", "a\\b", "..", ".hidden", "a b", "", "XAU$USD"]
)
def test_invalid_symbol_rejected(symbol: str) -> None:
    with pytest.raises(ValueError):
        validate_symbol(symbol)


def test_unsupported_symbol_rejected() -> None:
    with pytest.raises(ValueError):
        validate_symbol("EURUSD")


def test_build_hour_url_zero_indexed_month() -> None:
    january = datetime(2024, 1, 5, 13, 0, tzinfo=UTC)
    assert build_hour_url("XAUUSD", january) == (
        "https://datafeed.dukascopy.com/datafeed/XAUUSD/2024/00/05/13h_ticks.bi5"
    )
    december = datetime(2024, 12, 31, 23, 0, tzinfo=UTC)
    assert "/2024/11/31/23h_ticks.bi5" in build_hour_url("XAUUSD", december)


def test_price_scaling_exact() -> None:
    raw = make_record(0, 2000123, 1999877, 0.0, 0.0)
    ticks = list(iter_ticks(raw, HOUR_START_MS))
    assert len(ticks) == 1
    assert ticks[0].ask == 2000123 / 1000.0
    assert ticks[0].bid == 1999877 / 1000.0


def test_decompress_roundtrip() -> None:
    record = make_record(1500, 2000000, 1999000, 0.5, 1.25)
    assert decompress_bi5(make_bi5([record])) == record


def test_empty_payload_returns_no_ticks() -> None:
    assert decompress_bi5(b"") == b""
    assert list(iter_ticks(b"", 0)) == []


def test_corrupt_lzma_raises() -> None:
    with pytest.raises(ValueError):
        decompress_bi5(b"this is definitely not an lzma stream")


def test_bad_record_length_rejected() -> None:
    with pytest.raises(ValueError):
        list(iter_ticks(b"\x00" * 21, 0))


def test_tick_offset_spill_rejected() -> None:
    raw = make_record(3_600_000, 2000000, 1999000, 0.5, 0.5)
    with pytest.raises(ValueError, match="implausible tick"):
        list(iter_ticks(raw, HOUR_START_MS))


def test_tick_crossed_book_rejected() -> None:
    raw = make_record(0, 1999000, 2000000, 0.5, 0.5)
    with pytest.raises(ValueError, match="implausible tick"):
        list(iter_ticks(raw, HOUR_START_MS))


def test_tick_zero_bid_rejected() -> None:
    raw = make_record(0, 1000, 0, 0.5, 0.5)
    with pytest.raises(ValueError, match="implausible tick"):
        list(iter_ticks(raw, HOUR_START_MS))


def test_timestamp_offset_applied() -> None:
    raw = make_record(61_500, 2000000, 1999000, 0.5, 0.5)
    ticks = list(iter_ticks(raw, HOUR_START_MS))
    assert ticks[0].ts_ms == HOUR_START_MS + 61_500


def test_m1_alignment() -> None:
    raw = make_bi5(
        [
            _tick_record(0, 2000000),
            _tick_record(59_999, 2001000),
            _tick_record(60_000, 2002000),
            _tick_record(119_999, 2003000),
        ]
    )
    bars = aggregate_ticks_to_m1(iter_ticks(decompress_bi5(raw), HOUR_START_MS))
    assert [bar.ts for bar in bars] == [HOUR_START_MS, HOUR_START_MS + 60_000]
    assert bars[0].open == 2000.0
    assert bars[0].close == 2001.0
    assert bars[1].open == 2002.0
    assert bars[1].close == 2003.0


def test_ohlc_from_bid() -> None:
    raw = make_bi5(
        [
            make_record(0, 2000_000, 1998_000, 1.0, 1.0),  # bid 1998
            make_record(1_000, 2004_000, 2000_000, 1.0, 1.0),  # bid 2000 (high)
            make_record(2_000, 1998_000, 1994_000, 1.0, 1.0),  # bid 1994 (low, close)
        ]
    )
    bars = aggregate_ticks_to_m1(iter_ticks(decompress_bi5(raw), HOUR_START_MS))
    assert len(bars) == 1
    bar = bars[0]
    assert bar.open == pytest.approx(1998.0, abs=1e-9)
    assert bar.close == pytest.approx(1994.0, abs=1e-9)
    assert bar.high == pytest.approx(2000.0, abs=1e-9)
    assert bar.low == pytest.approx(1994.0, abs=1e-9)


def test_volume_sum() -> None:
    raw = make_bi5(
        [
            _tick_record(0, 2000000, 0.5, 1.25),
            _tick_record(1_000, 2000000, 0.5, 0.5),
            _tick_record(2_000, 2000000, 1.0, 1.0),
        ]
    )
    bars = aggregate_ticks_to_m1(iter_ticks(decompress_bi5(raw), HOUR_START_MS))
    assert bars[0].volume == 0.5 + 1.25 + 0.5 + 0.5 + 1.0 + 1.0
    assert bars[0].volume == 4.75


def test_empty_minutes_not_emitted() -> None:
    raw = make_bi5(
        [_tick_record(0, 2000000), _tick_record(300_000, 2001000)]
    )
    bars = aggregate_ticks_to_m1(iter_ticks(decompress_bi5(raw), HOUR_START_MS))
    assert [bar.ts for bar in bars] == [HOUR_START_MS, HOUR_START_MS + 300_000]


def test_bars_sorted_and_unique() -> None:
    raw = make_bi5(
        [
            _tick_record(300_000, 2001000),
            _tick_record(30_000, 2003000),
            _tick_record(0, 2000000),
            _tick_record(90_000, 2004000),
            _tick_record(300_000, 2002000),
        ]
    )
    bars = aggregate_ticks_to_m1(iter_ticks(decompress_bi5(raw), HOUR_START_MS))
    ts_values = [bar.ts for bar in bars]
    assert ts_values == sorted(set(ts_values))
    assert ts_values == [HOUR_START_MS, HOUR_START_MS + 60_000, HOUR_START_MS + 300_000]
    # out-of-order ticks still pick open/close by timestamp order
    assert bars[0].open == 2000.0
    assert bars[0].close == 2003.0
    assert bars[0].high == 2003.0
    assert bars[1].open == 2004.0
    assert bars[1].close == 2004.0
    assert bars[2].open == 2001.0
    assert bars[2].close == 2002.0


# ------------------------------------------------------------------- fetch
def test_fetch_hour_404_returns_none() -> None:
    body, calls = _run_fetch_hour(
        lambda request, _call: httpx.Response(404, request=request)
    )
    assert body is None
    assert calls == 1


def test_fetch_hour_retries_on_500_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(fetch_mod.asyncio, "sleep", fake_sleep)

    def handler(request: httpx.Request, call: int) -> httpx.Response:
        if call <= 2:
            return httpx.Response(500, request=request)
        return httpx.Response(200, content=b"hour-body", request=request)

    body, calls = _run_fetch_hour(handler)
    assert body == b"hour-body"
    assert calls == 3
    assert len(sleeps) == 2


def test_fetch_hour_gives_up_after_max_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(fetch_mod.asyncio, "sleep", fake_sleep)
    body, calls = _run_fetch_hour(
        lambda request, _call: httpx.Response(500, request=request)
    )
    assert body is None
    assert calls == 5
