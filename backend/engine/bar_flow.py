"""Bar-level execution flow: pending triggers, protective exits and stop-out."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from backend.engine.execution import (
    PositionExit,
    evaluate_pending,
    evaluate_protective,
    stop_out_exits,
)
from backend.engine.ledger import Ledger
from backend.engine.models import Bar, EngineEvent, Fill, Order, Position, Side, Trade
from backend.engine.sizing import required_margin
from backend.symbols import SymbolSpec

STOP_OUT_MARGIN_FRACTION = 0.5

EventCallback = Callable[[EngineEvent], None]
FillCallback = Callable[[Fill], None]
CloseCallback = Callable[[Trade], None]


@dataclass(frozen=True, slots=True)
class BarTriggers:
    """Fills and newly opened position ids produced by pending triggers."""

    fills: tuple[Fill, ...]
    opened_ids: frozenset[int]


def open_position(
    spec: SymbolSpec,
    ledger: Ledger,
    side: Side,
    qty: float,
    price: float,
    ts: int,
    sl: float | None,
    tp: float | None,
) -> Position:
    """Open and return a ledger position with its risk and margin attached."""
    risk_amount = abs(price - sl) * qty * spec.contract_size if sl is not None else 0.0
    margin = required_margin(qty, spec.contract_size, price, spec.leverage)
    return ledger.open_position(
        side=side,
        qty=qty,
        entry_price=price,
        ts=ts,
        sl=sl,
        tp=tp,
        risk_amount=risk_amount,
        margin=margin,
    )


def trigger_pending(
    bar: Bar,
    pending: list[Order],
    spec: SymbolSpec,
    ledger: Ledger,
    emit_fill: FillCallback,
    emit_event: EventCallback | None = None,
) -> BarTriggers:
    """Evaluate resting orders in order and fill triggered ones on ``bar``."""
    fills: list[Fill] = []
    opened: set[int] = set()
    for trigger in evaluate_pending(bar, pending, spec.spread):
        order = _pop_order(pending, trigger.order_id)
        margin = required_margin(order.qty, spec.contract_size, trigger.fill_price, spec.leverage)
        if len(ledger.positions) >= 20 or margin > ledger.free_margin:
            if emit_event is not None:
                emit_event(
                    EngineEvent(
                        "order_rejected",
                        bar.ts,
                        {"order_id": order.id, "reason": "max_positions_or_margin"},
                    )
                )
            continue
        position = open_position(
            spec, ledger, order.side, order.qty, trigger.fill_price, bar.ts, order.sl, order.tp
        )
        opened.add(position.id)
        fill = Fill(
            order_id=order.id,
            position_id=position.id,
            side=order.side,
            qty=order.qty,
            price=trigger.fill_price,
            ts=bar.ts,
            kind="open",
        )
        fills.append(fill)
        emit_fill(fill)
    return BarTriggers(fills=tuple(fills), opened_ids=frozenset(opened))


def apply_protective(
    bar: Bar,
    spec: SymbolSpec,
    ledger: Ledger,
    emit_close: CloseCallback,
    skip_ids: Iterable[int] = (),
) -> list[Trade]:
    """Evaluate SL/TP for eligible positions and close the triggered ones."""
    exits = evaluate_protective(bar, ledger.positions, spec.spread, skip_ids=skip_ids)
    return _close_exits(exits, ledger, bar.ts, emit_close)


def apply_stop_out(
    bar: Bar,
    spec: SymbolSpec,
    ledger: Ledger,
    emit_close: CloseCallback,
    emit_event: EventCallback,
) -> list[Trade]:
    """If equity <= 0.5 * used_margin at the close, close everything at close."""
    if not ledger.positions:
        return []
    account = ledger.account()
    if account.equity > STOP_OUT_MARGIN_FRACTION * account.used_margin:
        return []
    exits = stop_out_exits(ledger.positions, bar, spec.spread)
    trades = _close_exits(exits, ledger, bar.ts, emit_close)
    emit_event(
        EngineEvent(
            "stop_out",
            bar.ts,
            {
                "equity": account.equity,
                "used_margin": account.used_margin,
                "closed": len(exits),
            },
        )
    )
    return trades


def _pop_order(pending: list[Order], order_id: int) -> Order:
    for index, order in enumerate(pending):
        if order.id == order_id:
            return pending.pop(index)
    raise KeyError(order_id)


def _close_exits(
    exits: Iterable[PositionExit], ledger: Ledger, ts: int, emit_close: CloseCallback
) -> list[Trade]:
    trades: list[Trade] = []
    for exit_ in exits:
        trade = ledger.close_position(
            exit_.position_id, exit_.exit_price, ts, exit_.reason
        )
        trades.append(trade)
        emit_close(trade)
    return trades
