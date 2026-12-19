"""Pure execution rules: spread, triggers, gaps, SL/TP precedence, stop-out."""

from __future__ import annotations

from backend.engine.execution import (
    evaluate_bar,
    evaluate_pending,
    evaluate_protective,
    market_fill_price,
    stop_out_exits,
)
from backend.engine.models import Bar, Order, OrderType, Position, Side

SPREAD = 0.30
TS = 1_700_000_000


def bar(o: float, h: float, lo: float, c: float, ts: int = TS) -> Bar:
    return Bar(ts=ts, o=o, h=h, l=lo, c=c, v=1.0)


def order(
    oid: int = 1,
    side: Side = Side.LONG,
    order_type: OrderType = OrderType.LIMIT,
    price: float = 100.0,
) -> Order:
    return Order(
        id=oid,
        side=side,
        type=order_type,
        qty=1.0,
        price=price,
        sl=None,
        tp=None,
        placed_ts=TS,
        risk_pct=None,
    )


def position(
    pid: int = 1,
    side: Side = Side.LONG,
    entry: float = 100.0,
    sl: float | None = None,
    tp: float | None = None,
) -> Position:
    return Position(
        id=pid,
        side=side,
        qty=1.0,
        entry_price=entry,
        entry_ts=TS,
        sl=sl,
        tp=tp,
        commission_paid=0.0,
        risk_amount=10.0,
        mae=0.0,
        mfe=0.0,
        margin=100.0,
    )


def test_market_fill_pays_spread_on_buys_only() -> None:
    assert market_fill_price(100.0, Side.LONG, SPREAD) == 100.3
    assert market_fill_price(100.0, Side.SHORT, SPREAD) == 100.0


def test_long_limit_trigger_uses_ask_low_and_gap_fill() -> None:
    pending = [order(side=Side.LONG, order_type=OrderType.LIMIT, price=100.0)]
    # ask_low = 99.8 + 0.3 = 100.1 > 100 -> not triggered although bid low <= 100.
    assert evaluate_pending(bar(100.5, 100.6, 99.8, 100.0), pending, SPREAD) == ()
    # ask_low = 99.7 + 0.3 = 100.0 -> exact touch fills at the limit (open above).
    hit = evaluate_pending(bar(100.5, 100.6, 99.7, 100.0), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in hit] == [(1, 100.0)]
    # Gap down through the limit: ask_open = 99.0 + 0.3 = 99.3 (better fill).
    gap = evaluate_pending(bar(99.0, 99.5, 98.8, 99.4), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in gap] == [(1, 99.3)]
    # Gap down with open still above limit: ask_open > price -> fill at limit.
    partial_gap = evaluate_pending(bar(100.2, 100.4, 99.6, 99.8), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in partial_gap] == [(1, 100.0)]


def test_long_stop_trigger_uses_ask_high_and_gap_fill() -> None:
    pending = [order(side=Side.LONG, order_type=OrderType.STOP, price=101.0)]
    # ask_high = 100.6 + 0.3 = 100.9 < 101.
    assert evaluate_pending(bar(100.0, 100.6, 99.5, 100.2), pending, SPREAD) == ()
    # ask_high = 100.7 + 0.3 = 101.0 -> fills at stop.
    hit = evaluate_pending(bar(100.0, 100.7, 99.5, 100.5), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in hit] == [(1, 101.0)]
    # Gap up through the stop: ask_open = 101.5 + 0.3 = 101.8 (worse fill).
    gap = evaluate_pending(bar(101.5, 102.0, 101.0, 101.7), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in gap] == [(1, 101.8)]


def test_short_limit_trigger_uses_bid_high_and_gap_fill() -> None:
    pending = [order(side=Side.SHORT, order_type=OrderType.LIMIT, price=100.0)]
    # bid high 99.9 < 100 (ask high would be 100.2): not triggered.
    assert evaluate_pending(bar(99.5, 99.9, 99.0, 99.2), pending, SPREAD) == ()
    hit = evaluate_pending(bar(99.5, 100.0, 99.0, 99.8), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in hit] == [(1, 100.0)]
    # Gap up through the limit: open 101 > 100 -> fills at 101.
    gap = evaluate_pending(bar(101.0, 101.5, 100.5, 101.2), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in gap] == [(1, 101.0)]


def test_short_stop_trigger_uses_bid_low_and_gap_fill() -> None:
    pending = [order(side=Side.SHORT, order_type=OrderType.STOP, price=99.0)]
    assert evaluate_pending(bar(99.5, 100.0, 99.1, 99.4), pending, SPREAD) == ()
    hit = evaluate_pending(bar(99.5, 100.0, 99.0, 99.1), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in hit] == [(1, 99.0)]
    # Gap down through the stop: open 98 < 99 -> fills at 98 (worse for seller).
    gap = evaluate_pending(bar(98.0, 98.5, 97.5, 98.2), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in gap] == [(1, 98.0)]


def test_multiple_pending_orders_all_evaluated_in_order() -> None:
    pending = [
        order(1, Side.LONG, OrderType.LIMIT, 100.0),
        order(2, Side.SHORT, OrderType.LIMIT, 100.0),
        order(3, Side.LONG, OrderType.LIMIT, 90.0),
    ]
    triggers = evaluate_pending(bar(100.0, 100.5, 99.5, 100.0), pending, SPREAD)
    assert [(t.order_id, t.fill_price) for t in triggers] == [(1, 100.0), (2, 100.0)]


def test_long_sl_and_tp_with_gap_slippage() -> None:
    pos = position(side=Side.LONG, entry=100.0, sl=95.0, tp=105.0)
    # Nothing touched.
    assert evaluate_protective(bar(100.0, 104.0, 96.0, 101.0), [pos], SPREAD) == ()
    # SL touched (bid low <= sl): fills at min(sl, open) = 95.
    sl_hit = evaluate_protective(bar(100.0, 100.5, 94.9, 95.5), [pos], SPREAD)
    assert [(e.position_id, e.exit_price, e.reason) for e in sl_hit] == [(1, 95.0, "sl")]
    # Gap down through SL: open 93 < 95 -> fills at open 93.
    sl_gap = evaluate_protective(bar(93.0, 94.0, 92.0, 93.5), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in sl_gap] == [(93.0, "sl")]
    # TP touched (bid high >= tp): fills at max(tp, open) = 105.
    tp_hit = evaluate_protective(bar(100.0, 105.1, 99.0, 104.0), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in tp_hit] == [(105.0, "tp")]
    # Gap up through TP: open 107 > 105 -> fills at 107.
    tp_gap = evaluate_protective(bar(107.0, 108.0, 106.0, 107.5), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in tp_gap] == [(107.0, "tp")]


def test_short_sl_and_tp_are_ask_based_with_gap_slippage() -> None:
    pos = position(side=Side.SHORT, entry=100.0, sl=105.0, tp=98.0)
    # high + spread = 104.9 < 105; low + spread = 98.1 > 98 -> nothing.
    assert evaluate_protective(bar(100.0, 104.6, 97.8, 100.0), [pos], SPREAD) == ()
    # high + spread = 104.8 + 0.3 = 105.1 >= 105 -> fill at max(105, open+spread).
    sl_hit = evaluate_protective(bar(104.0, 104.8, 103.0, 104.5), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in sl_hit] == [(105.0, "sl")]
    # Gap up: open 107 -> ask_open 107.3 > SL -> fill at 107.3.
    sl_gap = evaluate_protective(bar(107.0, 108.0, 106.0, 107.5), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in sl_gap] == [(107.3, "sl")]
    # low + spread = 97.6 + 0.3 = 97.9 <= 98 -> TP at min(tp, ask_open).
    tp_hit = evaluate_protective(bar(100.0, 100.5, 97.6, 99.0), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in tp_hit] == [(98.0, "tp")]
    # Gap down: open 97 -> ask_open 97.3 < TP -> fill at 97.3.
    tp_gap = evaluate_protective(bar(97.0, 97.8, 96.5, 97.5), [pos], SPREAD)
    assert [(e.exit_price, e.reason) for e in tp_gap] == [(97.3, "tp")]


def test_both_sl_and_tp_touched_same_bar_sl_wins() -> None:
    long_pos = position(1, Side.LONG, 100.0, sl=95.0, tp=105.0)
    long_exits = evaluate_protective(bar(100.0, 110.0, 90.0, 100.0), [long_pos], SPREAD)
    assert [(e.position_id, e.exit_price, e.reason) for e in long_exits] == [(1, 95.0, "sl")]

    short_pos = position(2, Side.SHORT, 100.0, sl=105.0, tp=95.0)
    short_exits = evaluate_protective(bar(100.0, 110.0, 90.0, 100.0), [short_pos], SPREAD)
    assert [(e.position_id, e.exit_price, e.reason) for e in short_exits] == [(2, 105.0, "sl")]

    # Both touched on a gap bar: SL still wins over TP.
    gap_long = position(3, Side.LONG, 100.0, sl=95.0, tp=105.0)
    gap_exits = evaluate_protective(bar(106.0, 108.0, 90.0, 92.0), [gap_long], SPREAD)
    assert [(e.exit_price, e.reason) for e in gap_exits] == [(95.0, "sl")]


def test_protective_skips_newly_opened_and_no_sl_tp_is_noop() -> None:
    old = position(1, Side.LONG, 100.0, sl=95.0, tp=105.0)
    new = position(2, Side.LONG, 100.0, sl=95.0, tp=105.0)
    exits = evaluate_protective(bar(100.0, 100.5, 90.0, 94.0), [old, new], SPREAD, skip_ids={2})
    assert [e.position_id for e in exits] == [1]
    bare = position(3, Side.LONG, 100.0)
    assert evaluate_protective(bar(100.0, 200.0, 1.0, 100.0), [bare], SPREAD) == ()


def test_evaluate_bar_combines_triggers_and_exits() -> None:
    pending = [order(1, Side.LONG, OrderType.LIMIT, 100.0)]
    positions = [position(5, Side.LONG, 100.0, sl=95.0, tp=105.0)]
    evaluation = evaluate_bar(bar(100.0, 100.5, 94.0, 99.0), pending, positions, SPREAD)
    assert [(t.order_id, t.fill_price) for t in evaluation.triggers] == [(1, 100.0)]
    assert [(e.position_id, e.exit_price, e.reason) for e in evaluation.exits] == [
        (5, 95.0, "sl")
    ]


def test_stop_out_exits_at_bar_close_with_spread() -> None:
    positions = [
        position(1, Side.LONG, 100.0),
        position(2, Side.SHORT, 100.0),
        position(3, Side.LONG, 101.0),
    ]
    exits = stop_out_exits(positions, bar(100.0, 101.0, 99.0, 99.5), SPREAD)
    assert [(e.position_id, e.exit_price, e.reason) for e in exits] == [
        (1, 99.5, "stop_out"),
        (2, 99.8, "stop_out"),
        (3, 99.5, "stop_out"),
    ]
