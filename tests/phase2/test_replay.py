"""Session-level integration: stop-out, hedging, manual closes and order limits."""

from __future__ import annotations

from pathlib import Path

import pytest
from factories import BASE_TS, rows_from_ohlc, write_symbol_parquet

from backend.engine.errors import OrderRejected
from backend.engine.models import Fill, Order, OrderType, Side
from backend.engine.replay import ReplaySession
from backend.engine.trading import MAX_OPEN_POSITIONS, MAX_PENDING_ORDERS
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec


def make_session(
    tmp_path: Path,
    spec: SymbolSpec,
    ohlc: list[tuple[float, float, float, float]],
    balance: float = 1_000.0,
    tf_s: int = 60,
) -> tuple[ParquetStore, ReplaySession]:
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", rows_from_ohlc(ohlc))
    store = ParquetStore(data_dir)
    session = ReplaySession(store, spec, "XAUUSD", BASE_TS, tf_s, balance)
    return store, session


def test_stop_out_closes_all_at_bar_close_and_emits_event(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    store, session = make_session(
        tmp_path,
        xau_spec,
        [(100.0, 100.5, 99.5, 100.0), (90.0, 91.0, 89.0, 90.0), (90.0, 90.5, 89.5, 90.0)],
    )
    try:
        fill = session.place_order(Side.LONG, OrderType.MARKET, qty=1.0)
        assert isinstance(fill, Fill)
        assert fill.price == pytest.approx(100.3)

        result = session.step(1)
        assert session.positions == []
        assert len(result.trades) == 1
        trade = result.trades[0]
        assert trade.exit_reason == "stop_out"
        assert trade.exit_price == pytest.approx(90.0)
        assert trade.pnl_gross == pytest.approx((90.0 - 100.3) * 100.0)
        assert [event.type for event in result.events] == ["close", "stop_out"]
        payload = result.events[-1].payload
        assert payload["closed"] == 1
        assert payload["equity"] == pytest.approx(-30.0)
        assert payload["used_margin"] == pytest.approx(100.3)
        account = session.account()
        assert account.equity == pytest.approx(-30.0)
        assert account.balance == pytest.approx(-30.0)
        assert account.used_margin == 0.0
        assert account.free_margin == pytest.approx(-30.0)
        assert account.margin_level is None
    finally:
        store.close()


def test_short_enters_at_bid_and_manual_close_pays_spread(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    store, session = make_session(tmp_path, xau_spec, [(100.0, 100.5, 99.5, 100.0)])
    try:
        fill = session.place_order(Side.SHORT, OrderType.MARKET, qty=1.0)
        assert isinstance(fill, Fill)
        assert fill.price == pytest.approx(100.0)
        trade = session.close_position(fill.position_id)
        assert trade.exit_reason == "manual"
        assert trade.exit_price == pytest.approx(100.3)
        assert trade.pnl_net == pytest.approx(-30.0)
        assert session.account().balance == pytest.approx(970.0)
    finally:
        store.close()


def test_hedging_keeps_long_and_short_positions_open(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    store, session = make_session(
        tmp_path,
        xau_spec,
        [(100.0, 100.5, 99.5, 100.0), (100.0, 100.5, 99.5, 100.0)],
        balance=10_000.0,
    )
    try:
        long_fill = session.place_order(Side.LONG, OrderType.MARKET, qty=1.0)
        short_fill = session.place_order(Side.SHORT, OrderType.MARKET, qty=1.0)
        assert isinstance(long_fill, Fill) and isinstance(short_fill, Fill)
        assert [(p.id, p.side) for p in session.positions] == [
            (long_fill.position_id, Side.LONG),
            (short_fill.position_id, Side.SHORT),
        ]
        result = session.step(1)
        assert result.trades == []
        assert len(session.positions) == 2
        # Long floating -30.0, short floating (100 - 100.3) * 100 = -30.0.
        assert session.account().floating_pnl == pytest.approx(-60.0)
    finally:
        store.close()


def test_position_and_pending_order_limits(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    store, session = make_session(
        tmp_path, xau_spec, [(100.0, 100.5, 99.5, 100.0)], balance=1_000_000.0
    )
    try:
        for index in range(MAX_OPEN_POSITIONS):
            fill = session.place_order(Side.LONG, OrderType.MARKET, qty=0.01)
            assert isinstance(fill, Fill)
            assert fill.position_id == index + 1
        with pytest.raises(OrderRejected) as excinfo:
            session.place_order(Side.LONG, OrderType.MARKET, qty=0.01)
        assert excinfo.value.reason == "max_positions"

        for index in range(MAX_PENDING_ORDERS):
            order = session.place_order(
                Side.LONG, OrderType.LIMIT, entry_price=90.0 - index * 0.1, sl=50.0, qty=0.01
            )
            assert isinstance(order, Order)
            assert order.price == pytest.approx(90.0 - index * 0.1)
        with pytest.raises(OrderRejected) as excinfo:
            session.place_order(
                Side.LONG, OrderType.LIMIT, entry_price=50.0, sl=45.0, qty=0.01
            )
        assert excinfo.value.reason == "max_pending"
        assert len(session.pending_orders) == MAX_PENDING_ORDERS
    finally:
        store.close()
