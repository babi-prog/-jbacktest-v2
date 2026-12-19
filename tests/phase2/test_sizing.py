"""Risk-based sizing, rounding, validation reasons and margin checks."""

from __future__ import annotations

import pytest
from factories import BASE_TS

from backend.engine.models import Fill, OrderType, Side
from backend.engine.replay import ReplaySession
from backend.engine.sizing import floor_to_step, plan_order, required_margin
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec


def plan(spec: SymbolSpec, **overrides: object):
    params: dict[str, object] = {
        "spec": spec,
        "side": Side.LONG,
        "entry_price": 2000.0,
        "sl": 1990.0,
        "tp": 2030.0,
        "qty": None,
        "risk_pct": 1.0,
        "balance": 10_000.0,
        "free_margin": 10_000.0,
    }
    params.update(overrides)
    return plan_order(**params)  # type: ignore[arg-type]


def test_floor_to_step() -> None:
    assert floor_to_step(0.0666, 0.01) == 0.06
    assert floor_to_step(0.069999999, 0.01) == 0.06
    assert floor_to_step(1.239, 0.01) == 1.23
    assert floor_to_step(3.0, 0.01) == 3.0
    assert floor_to_step(0.0, 0.01) == 0.0
    assert floor_to_step(-5.0, 0.01) == 0.0
    with pytest.raises(ValueError):
        floor_to_step(1.0, 0.0)


def test_required_margin() -> None:
    assert required_margin(1.0, 100.0, 2000.0, 100.0) == pytest.approx(2000.0)
    assert required_margin(0.1, 100.0, 2000.0, 50.0) == pytest.approx(400.0)
    with pytest.raises(ValueError):
        required_margin(1.0, 100.0, 2000.0, 0.0)


def test_risk_sizing_xauusd(xau_spec: SymbolSpec) -> None:
    # 1% of 10,000 = 100; risk/lot = |2000-1990| * 100 = 1000 -> 0.1 lots.
    result = plan(xau_spec)
    assert result.valid is True
    assert result.reason is None
    assert result.qty == pytest.approx(0.1)
    assert result.risk_amount == pytest.approx(100.0)
    assert result.reward_amount == pytest.approx(300.0)  # 30 * 0.1 * 100
    assert result.rr == pytest.approx(3.0)
    assert result.margin == pytest.approx(200.0)  # 0.1*100*2000/100


def test_risk_sizing_rounds_down_to_lot_step(xau_spec: SymbolSpec) -> None:
    # risk/lot = 15 * 100 = 1500 -> 100/1500 = 0.0666 -> 0.06 lots.
    result = plan(xau_spec, sl=1985.0, tp=2030.0)
    assert result.valid is True
    assert result.qty == pytest.approx(0.06)
    assert result.risk_amount == pytest.approx(90.0)
    assert result.reward_amount == pytest.approx(180.0)
    assert result.rr == pytest.approx(2.0)
    assert result.margin == pytest.approx(120.0)


def test_short_risk_sizing_mirrors_long(xau_spec: SymbolSpec) -> None:
    result = plan(xau_spec, side=Side.SHORT, sl=2010.0, tp=1970.0)
    assert result.valid is True
    assert result.qty == pytest.approx(0.1)
    assert result.risk_amount == pytest.approx(100.0)
    assert result.reward_amount == pytest.approx(300.0)
    assert result.rr == pytest.approx(3.0)


def test_explicit_qty_floors_to_lot_step_and_computes_risk(xau_spec: SymbolSpec) -> None:
    result = plan(xau_spec, qty=0.129, risk_pct=None)
    assert result.valid is True
    assert result.qty == pytest.approx(0.12)
    assert result.risk_amount == pytest.approx(120.0)
    assert result.reward_amount == pytest.approx(360.0)
    assert result.margin == pytest.approx(240.0)
    assert plan(xau_spec, qty=0.129, risk_pct=5.0).qty == pytest.approx(0.12)


def test_risk_size_below_min_lot_is_rejected(xau_spec: SymbolSpec) -> None:
    result = plan(xau_spec, balance=100.0, entry_price=2000.0, sl=1900.0, tp=2100.0)
    assert result.valid is False
    assert result.reason == "below_min_lot"
    assert result.qty == 0.0
    assert plan(xau_spec, qty=0.004, risk_pct=None).reason == "below_min_lot"


def test_risk_size_above_max_lot_is_rejected(xau_spec: SymbolSpec) -> None:
    result = plan(xau_spec, balance=1e12, risk_pct=100.0, sl=1999.0, tp=2001.0)
    assert result.valid is False
    assert result.reason == "above_max_lot"
    assert plan(xau_spec, qty=101.0, risk_pct=None).reason == "above_max_lot"


def test_sl_must_be_on_losing_side(xau_spec: SymbolSpec) -> None:
    assert plan(xau_spec, sl=2000.0).reason == "invalid_sl"
    assert plan(xau_spec, sl=2001.0).reason == "invalid_sl"
    assert plan(xau_spec, side=Side.SHORT, sl=1999.0).reason == "invalid_sl"
    assert plan(xau_spec, side=Side.SHORT, sl=2000.0).reason == "invalid_sl"
    assert plan(xau_spec, sl=2001.0, qty=0.1, risk_pct=None).reason == "invalid_sl"


def test_tp_must_be_on_winning_side(xau_spec: SymbolSpec) -> None:
    assert plan(xau_spec, tp=2000.0).reason == "invalid_tp"
    assert plan(xau_spec, tp=1999.0).reason == "invalid_tp"
    assert plan(xau_spec, side=Side.SHORT, sl=2010.0, tp=2001.0).reason == "invalid_tp"
    assert plan(xau_spec, side=Side.SHORT, sl=2010.0, tp=2000.0).reason == "invalid_tp"
    assert plan(xau_spec, tp=None).valid is True
    no_tp = plan(xau_spec, tp=None)
    assert no_tp.reward_amount is None
    assert no_tp.rr is None


def test_missing_inputs_and_bad_values(xau_spec: SymbolSpec) -> None:
    assert plan(xau_spec, sl=None, risk_pct=1.0).reason == "missing_sl"
    assert plan(xau_spec, qty=None, risk_pct=None).reason == "missing_size"
    assert plan(xau_spec, risk_pct=0.0).reason == "invalid_risk"
    assert plan(xau_spec, risk_pct=-1.0).reason == "invalid_risk"
    assert plan(xau_spec, qty=0.0, risk_pct=None).reason == "invalid_qty"
    assert plan(xau_spec, qty=-1.0, risk_pct=None).reason == "invalid_qty"
    assert plan(xau_spec, qty=float("nan"), risk_pct=None).reason == "invalid_qty"
    assert plan(xau_spec, entry_price=0.0, qty=0.1, risk_pct=None).reason == "invalid_price"
    assert plan(xau_spec, entry_price=float("inf"), qty=0.1, risk_pct=None).reason == (
        "invalid_price"
    )


def test_margin_above_free_margin_is_rejected(xau_spec: SymbolSpec) -> None:
    # qty=1 lot -> margin = 1*100*2000/100 = 2000 > free_margin 1500.
    result = plan(xau_spec, qty=1.0, risk_pct=None, free_margin=1500.0)
    assert result.valid is False
    assert result.reason == "insufficient_margin"
    assert result.qty == pytest.approx(1.0)
    assert result.margin == pytest.approx(2000.0)
    # Exactly enough free margin is accepted.
    exact = plan(xau_spec, qty=1.0, risk_pct=None, free_margin=2000.0)
    assert exact.valid is True


def test_preview_and_place_share_one_sizing_path(
    store: ParquetStore, xau_spec: SymbolSpec
) -> None:
    session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    preview = session.preview_order(
        Side.LONG, OrderType.MARKET, sl=99.0, risk_pct=1.0
    )
    assert preview.valid is True
    placed = session.place_order(Side.LONG, OrderType.MARKET, sl=99.0, risk_pct=1.0)
    assert isinstance(placed, Fill)
    assert placed.qty == preview.qty
    position = session.positions[0]
    assert position.entry_price == placed.price
    assert position.qty == preview.qty
    assert position.risk_amount == pytest.approx(preview.risk_amount)
    assert position.margin == pytest.approx(preview.margin)


def test_preview_market_uses_visible_close_with_spread(
    store: ParquetStore, xau_spec: SymbolSpec
) -> None:
    session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0)
    close = session.last_bar.c  # type: ignore[union-attr]
    buy = session.preview_order(Side.LONG, OrderType.MARKET, qty=0.1)
    sell = session.preview_order(Side.SHORT, OrderType.MARKET, qty=0.1)
    assert buy.margin == pytest.approx(0.1 * 100.0 * (close + 0.30) / 100.0)
    assert sell.margin == pytest.approx(0.1 * 100.0 * close / 100.0)
