"""Incremental HTF aggregation tests (forming and closed candles)."""

from __future__ import annotations

from collections.abc import Sequence

from factories import BASE_TS, simple_rows

from backend.engine.models import Bar, Candle
from backend.engine.resample import IncrementalAggregator
from backend.engine.timeframes import anchor_for, bucket_start


def bar(ts: int, o: float, h: float, lo: float, c: float, v: float = 1.0) -> Bar:
    return Bar(ts=ts, o=o, h=h, l=lo, c=c, v=v)


def brute_candles(bars: Sequence[Bar], tf_s: int, anchor_s: int) -> list[Candle]:
    """Reference O(N) aggregation grouped by bucket start."""
    grouped: dict[int, list[Bar]] = {}
    order: list[int] = []
    for item in bars:
        key = bucket_start(item.ts, tf_s, anchor_s)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(item)
    result: list[Candle] = []
    for key in order:
        chunk = grouped[key]
        result.append(
            Candle(
                t=key,
                o=chunk[0].o,
                h=max(item.h for item in chunk),
                l=min(item.l for item in chunk),
                c=chunk[-1].c,
                v=sum(item.v for item in chunk),
            )
        )
    return result


def test_push_updates_forming_within_bucket() -> None:
    agg = IncrementalAggregator(900, 0)
    t = BASE_TS
    closed, forming = agg.push(bar(t, 100.0, 101.0, 99.0, 100.5, 2.0))
    assert closed is None
    assert forming == Candle(t=t, o=100.0, h=101.0, l=99.0, c=100.5, v=2.0)
    closed, forming = agg.push(bar(t + 60, 100.5, 102.0, 100.0, 101.5, 3.0))
    assert closed is None
    assert forming == Candle(t=t, o=100.0, h=102.0, l=99.0, c=101.5, v=5.0)
    closed, forming = agg.push(bar(t + 120, 101.5, 101.8, 98.0, 98.5, 1.5))
    assert closed is None
    assert forming == Candle(t=t, o=100.0, h=102.0, l=98.0, c=98.5, v=6.5)
    assert agg.forming == forming


def test_push_rolls_bucket_and_returns_closed() -> None:
    agg = IncrementalAggregator(900, 0)
    quarter = BASE_TS + 900
    agg.push(bar(BASE_TS, 100.0, 101.0, 99.0, 100.5, 2.0))
    agg.push(bar(BASE_TS + 60, 100.5, 102.0, 100.0, 101.5, 3.0))
    closed, forming = agg.push(bar(quarter, 101.5, 103.0, 101.0, 102.0, 4.0))
    assert closed == Candle(t=BASE_TS, o=100.0, h=102.0, l=99.0, c=101.5, v=5.0)
    assert forming == Candle(t=quarter, o=101.5, h=103.0, l=101.0, c=102.0, v=4.0)


def test_push_gap_emits_previous_bucket_only() -> None:
    agg = IncrementalAggregator(900, 0)
    agg.push(bar(BASE_TS, 100.0, 101.0, 99.0, 100.5, 2.0))
    gap_ts = BASE_TS + 3 * 900 + 120
    closed, forming = agg.push(bar(gap_ts, 110.0, 111.0, 109.0, 110.5, 1.0))
    assert closed == Candle(t=BASE_TS, o=100.0, h=101.0, l=99.0, c=100.5, v=2.0)
    assert forming is not None
    assert forming.t == bucket_start(gap_ts, 900, 0)
    assert forming.o == 110.0


def test_seed_from_bars_and_seed_candle() -> None:
    bars = [bar(BASE_TS + i * 60, 100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 1.0) for i in range(3)]
    agg = IncrementalAggregator(900, 0)
    forming = agg.seed(bars)
    assert forming == Candle(t=BASE_TS, o=100.0, h=103.0, l=99.0, c=102.5, v=3.0)
    seeded = Candle(t=BASE_TS, o=1.0, h=2.0, l=0.5, c=1.5, v=9.0)
    agg.seed_candle(seeded)
    assert agg.forming == seeded
    agg.seed_candle(None)
    assert agg.forming is None


def test_incremental_matches_brute_force_across_many_buckets() -> None:
    rows = simple_rows(137)
    bars = [Bar(ts=r[0], o=r[1], h=r[2], l=r[3], c=r[4], v=r[5]) for r in rows]
    for tf_s in (60, 300, 900, 3_600):
        anchor = anchor_for(tf_s)
        expected = brute_candles(bars, tf_s, anchor)
        agg = IncrementalAggregator(tf_s, anchor)
        closed: list[Candle] = []
        for item in bars:
            done, forming = agg.push(item)
            assert forming is not None
            if done is not None:
                closed.append(done)
        assert closed == expected[:-1]
        assert agg.forming == expected[-1]
