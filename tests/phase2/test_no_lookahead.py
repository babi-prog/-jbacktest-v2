"""No-look-ahead guarantees: forming candles, future independence, placement bar."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from factories import (
    BASE_TS,
    Row,
    rows_from_ohlc,
    simple_rows,
    write_symbol_parquet,
)

from backend.engine.errors import OrderRejected
from backend.engine.models import Candle, Fill, Order, OrderType, Side
from backend.engine.replay import ReplaySession
from backend.engine.timeframes import anchor_for, bucket_start
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec


def brute_buckets(rows: Sequence[Row], tf_s: int) -> list[Candle]:
    anchor = anchor_for(tf_s)
    grouped: dict[int, list[Row]] = {}
    order: list[int] = []
    for row in rows:
        key = bucket_start(row[0], tf_s, anchor)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(row)
    candles: list[Candle] = []
    for key in order:
        chunk = grouped[key]
        candles.append(
            Candle(
                t=key,
                o=chunk[0][1],
                h=max(item[2] for item in chunk),
                l=min(item[3] for item in chunk),
                c=chunk[-1][4],
                v=sum(item[5] for item in chunk),
            )
        )
    return candles


@pytest.fixture
def setup(tmp_path: Path, xau_spec: SymbolSpec):
    data_dir = tmp_path / "data"
    rows = simple_rows(100)
    write_symbol_parquet(data_dir, "XAUUSD", rows)
    store = ParquetStore(data_dir)
    try:
        yield store, rows, xau_spec
    finally:
        store.close()


def test_forming_candle_excludes_future_bars(setup) -> None:
    store, rows, spec = setup
    session = ReplaySession(store, spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    assert session.forming_candle == brute_buckets(rows[:1], 900)[0]

    result = session.step(9)  # reveal bars 1..9 -> 10 bars total
    assert result.advanced == 9
    expected = brute_buckets(rows[:10], 900)
    assert result.candle == expected[-1]
    assert session.forming_candle == expected[-1]
    assert result.new_closed == expected[:-1]
    assert session.next_ts == rows[10][0]

    result = session.step(5)  # reveal bars 10..14 -> 15 bars (end of 15m bucket)
    assert session.cursor_ts == rows[14][0]
    expected = brute_buckets(rows[:15], 900)
    assert result.new_closed == expected[:-1]
    assert session.forming_candle == expected[-1]
    assert session.next_ts == rows[15][0]

    result = session.step(1)  # bar 15 opens a new 15m bucket
    assert result.new_closed == [expected[-1]]
    assert session.forming_candle == brute_buckets(rows[:16], 900)[-1]
    assert session.cursor_ts == rows[15][0]


def test_full_run_new_closed_matches_brute_force(setup) -> None:
    store, rows, spec = setup
    session = ReplaySession(store, spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    expected = brute_buckets(rows, 900)
    collected: list[Candle] = []
    while not session.finished:
        result = session.step(7)
        collected.extend(result.new_closed)
    assert collected == expected[:-1]
    assert session.forming_candle == expected[-1]
    assert session.finished is True
    assert session.next_ts is None
    assert session.step(1).advanced == 0
    assert session.step(1).finished is True


def test_state_is_independent_of_future_bars(tmp_path: Path, xau_spec: SymbolSpec) -> None:
    prefix = simple_rows(60)
    future_a = simple_rows(40, start_ts=BASE_TS + 60 * 60, start_price=500.0)
    future_b = simple_rows(40, start_ts=BASE_TS + 60 * 60, start_price=10_000.0)
    stores: list[ParquetStore] = []
    sessions: list[ReplaySession] = []
    try:
        for index, future in enumerate((future_a, future_b)):
            data_dir = tmp_path / f"data_{index}"
            write_symbol_parquet(data_dir, "XAUUSD", [*prefix, *future])
            store = ParquetStore(data_dir)
            stores.append(store)
            session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0)
            # A resting limit far above the prefix (never triggers before the boundary).
            session.place_order(
                Side.SHORT, OrderType.LIMIT, entry_price=200.0, sl=210.0, qty=0.5
            )
            result = session.step(39)  # bars 1..39 revealed; bar 40 is the boundary
            assert result.advanced == 39
            assert session.cursor_ts == prefix[39][0]
            assert session.next_ts == prefix[40][0]
            sessions.append(session)
        left, right = sessions
        assert left.forming_candle == right.forming_candle
        assert left.positions == right.positions == []
        assert left.pending_orders == right.pending_orders
        assert left.account() == right.account()
        assert left.cursor_ts == right.cursor_ts == prefix[39][0]
        # Advance to the last identical bar; state is still independent of the suffix.
        left.step(20)
        right.step(20)
        assert left.cursor_ts == right.cursor_ts == prefix[59][0]
        assert left.next_ts == right.next_ts == future_a[0][0]
        assert left.forming_candle == right.forming_candle
        assert left.pending_orders == right.pending_orders
        assert left.account() == right.account()
    finally:
        for store in stores:
            store.close()


def test_jump_is_forward_only_and_finishes_at_eof(setup) -> None:
    store, rows, spec = setup
    session = ReplaySession(store, spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    with pytest.raises(ValueError):
        session.jump_to(BASE_TS)
    target = rows[50][0]
    result = session.jump_to(target)
    assert result.advanced == 50
    assert result.partial is False
    assert result.finished is False
    assert session.cursor_ts == target
    with pytest.raises(ValueError):
        session.jump_to(target - 1)
    beyond = session.jump_to(rows[-1][0] + 10_000)
    assert beyond.advanced == 49  # bars 51..99
    assert beyond.finished is True
    assert beyond.partial is False
    assert session.cursor_ts == rows[-1][0]


def test_jump_is_capped_at_hundred_thousand_bars(tmp_path: Path, xau_spec: SymbolSpec) -> None:
    data_dir = tmp_path / "data"
    rows = simple_rows(100_050)
    write_symbol_parquet(data_dir, "XAUUSD", rows)
    with ParquetStore(data_dir) as store:
        session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0)
        result = session.jump_to(rows[-1][0])
        assert result.advanced == 100_000
        assert result.partial is True
        assert result.finished is False
        assert session.cursor_ts == rows[100_000][0]


def test_pending_order_not_evaluated_on_placement_bar(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    ohlc = [
        (100.0, 100.5, 98.0, 100.0),  # bar0: ask_low 98.3 would cross a 100 limit
        (99.0, 99.5, 98.5, 99.0),  # bar1: triggers limit; low also below SL 99.0
        (99.0, 99.5, 98.0, 98.5),  # bar2: SL for the position opened on bar1
    ]
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", rows_from_ohlc(ohlc))
    with ParquetStore(data_dir) as store:
        session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 60, 10_000.0)
        placed = session.place_order(
            Side.LONG, OrderType.LIMIT, entry_price=100.0, sl=99.0, qty=1.0
        )
        assert isinstance(placed, Order)
        assert session.positions == []
        assert len(session.pending_orders) == 1

        # bar1: trigger fills at ask_open = 99.0 + 0.3 = 99.3; SL not checked same bar.
        result = session.step(1)
        assert session.cursor_ts == BASE_TS + 60
        assert session.pending_orders == []
        assert len(session.positions) == 1
        position = session.positions[0]
        assert position.entry_price == pytest.approx(99.3)
        assert position.entry_ts == BASE_TS + 60
        assert result.trades == []
        assert [fill.price for fill in result.fills] == [pytest.approx(99.3)]

        # bar2: older position now checked; SL fills at min(99.0, open 99.0) = 99.0.
        result = session.step(1)
        assert len(result.trades) == 1
        trade = result.trades[0]
        assert trade.exit_reason == "sl"
        assert trade.exit_price == pytest.approx(99.0)
        assert trade.pnl_gross == pytest.approx((99.0 - 99.3) * 100.0)
        assert session.positions == []


def test_market_order_not_stopped_on_placement_bar(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    ohlc = [
        (100.0, 100.5, 98.0, 100.0),  # bar0 low 98.0 below SL 99.5, must NOT be checked
        (99.0, 99.5, 98.5, 99.0),  # bar1: gap-down open 99.0 below SL -> fill at 99.0
    ]
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", rows_from_ohlc(ohlc))
    with ParquetStore(data_dir) as store:
        session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 60, 10_000.0)
        fill = session.place_order(Side.LONG, OrderType.MARKET, sl=99.5, qty=1.0)
        assert isinstance(fill, Fill)
        assert fill.price == pytest.approx(100.0 + 0.3)
        assert len(session.positions) == 1
        assert session.trades == []
        assert session.account().realized_pnl == 0.0

        # Next bar is checked: open 99.0 < SL 99.5 -> gap fill at open 99.0.
        result = session.step(1)
        assert len(result.trades) == 1
        trade = session.trades[-1]
        assert trade.exit_reason == "sl"
        assert trade.exit_price == pytest.approx(99.0)


def test_limit_without_entry_price_is_rejected(store: ParquetStore, xau_spec: SymbolSpec) -> None:
    session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    with pytest.raises(OrderRejected) as excinfo:
        session.place_order(Side.LONG, OrderType.LIMIT, sl=99.0, qty=1.0)
    assert excinfo.value.reason == "missing_price"
    preview = session.preview_order(Side.LONG, OrderType.LIMIT, sl=99.0, qty=1.0)
    assert preview.valid is False
    assert preview.reason == "missing_price"
