"""Timeframe parsing, bucket anchoring and market-session windows."""

from __future__ import annotations

import datetime as dt

import pytest

from backend.engine.market_sessions import session_of
from backend.engine.timeframes import anchor_for, bucket_end, bucket_start, parse_tf


def ts(*parts: int) -> int:
    return int(dt.datetime(*parts, tzinfo=dt.UTC).timestamp())


def test_parse_tf_canonical_units() -> None:
    assert parse_tf("1m") == 60
    assert parse_tf("5m") == 300
    assert parse_tf("15m") == 900
    assert parse_tf("30m") == 1_800
    assert parse_tf("1h") == 3_600
    assert parse_tf("4h") == 14_400
    assert parse_tf("1d") == 86_400
    assert parse_tf("1w") == 604_800
    assert parse_tf(" 15M ") == 900
    assert parse_tf(900) == 900
    assert parse_tf(60) == 60


@pytest.mark.parametrize(
    "value", ["", "0m", "2s", "8w", "abc", "-5m", "1.5h", 30, 59, 604_801, 0, -60, True]
)
def test_parse_tf_rejects_invalid(value: object) -> None:
    with pytest.raises(ValueError):
        parse_tf(value)  # type: ignore[arg-type]


def test_anchor_rules() -> None:
    assert anchor_for(60) == 0
    assert anchor_for(900) == 0
    assert anchor_for(14_400) == 0
    assert anchor_for(86_400) == 0  # DAILY_ANCHOR_UTC_HOUR = 0
    assert anchor_for(604_800) == 345_600
    monday = dt.datetime.fromtimestamp(345_600, tz=dt.UTC)
    assert monday.weekday() == 0
    assert monday.hour == 0
    for bad in (0, -1):
        with pytest.raises(ValueError):
            anchor_for(bad)


def test_bucket_start_intraday() -> None:
    t = ts(2024, 3, 1, 8, 7, 30)
    assert bucket_start(t, 900) == ts(2024, 3, 1, 8, 0, 0)
    assert bucket_end(t, 900) == ts(2024, 3, 1, 8, 14, 59)
    assert bucket_start(ts(2024, 3, 1, 9, 30), 14_400) == ts(2024, 3, 1, 8, 0, 0)
    assert bucket_start(ts(2024, 3, 1, 8, 0, 0), 900) == ts(2024, 3, 1, 8, 0, 0)
    assert bucket_start(ts(2024, 3, 1, 8, 15, 0), 900) == ts(2024, 3, 1, 8, 15, 0)
    with pytest.raises(ValueError):
        bucket_start(t, 0)


def test_bucket_start_daily_and_custom_anchor() -> None:
    t = ts(2024, 3, 1, 8, 0, 0)
    assert bucket_start(t, 86_400, anchor_for(86_400)) == ts(2024, 3, 1, 0, 0, 0)
    shifted = bucket_start(t, 86_400, 3_600)
    assert shifted == ts(2024, 3, 1, 1, 0, 0)
    assert (shifted - 3_600) % 86_400 == 0
    # Before the anchored session open, the bucket belongs to the prior day.
    assert bucket_start(ts(2024, 3, 1, 0, 30, 0), 86_400, 3_600) == ts(2024, 2, 29, 1, 0, 0)


def test_bucket_start_weekly_monday_anchor() -> None:
    anchor = anchor_for(604_800)
    wednesday = ts(2024, 3, 6, 12, 0, 0)
    monday = ts(2024, 3, 4, 0, 0, 0)
    assert bucket_start(wednesday, 604_800, anchor) == monday
    sunday_late = ts(2024, 3, 3, 23, 59, 0)
    previous_monday = ts(2024, 2, 26, 0, 0, 0)
    assert bucket_start(sunday_late, 604_800, anchor) == previous_monday
    assert bucket_start(monday, 604_800, anchor) == monday


def test_market_sessions_utc_windows() -> None:
    # 2024-03-01 is a Friday.
    assert session_of(ts(2024, 3, 1, 0, 0)) == "asia"
    assert session_of(ts(2024, 3, 1, 6, 59)) == "asia"
    assert session_of(ts(2024, 3, 1, 7, 0)) == "london"
    assert session_of(ts(2024, 3, 1, 11, 59)) == "london"
    assert session_of(ts(2024, 3, 1, 12, 0)) == "newyork"
    assert session_of(ts(2024, 3, 1, 20, 59)) == "newyork"
    assert session_of(ts(2024, 3, 1, 21, 0)) == "off"
    assert session_of(ts(2024, 3, 1, 23, 59)) == "off"
    # Weekend is always off.
    assert session_of(ts(2024, 3, 2, 10, 0)) == "off"
    assert session_of(ts(2024, 3, 3, 10, 0)) == "off"
