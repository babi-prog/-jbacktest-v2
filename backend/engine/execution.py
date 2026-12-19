"""Pure bar-evaluation rules (no mutation, no I/O).

Execution model (enforced by tests):
- Data is BID. Long entries and short exits pay ``ask = bid + spread``.
- A long LIMIT buy triggers when ``ask_low <= price`` (``ask_low = low + spread``)
  and fills at ``min(price, ask_open)`` on a gap down through the price.
- A long STOP buy triggers when ``ask_high >= price`` and fills at
  ``max(price, ask_open)`` on a gap up. Shorts mirror this using bid.
- Long SL triggers on ``low <= sl`` and fills at ``min(sl, open)`` (gap slippage).
  Long TP triggers on ``high >= tp`` and fills at ``max(tp, open)``.
- Short SL/TP are ask-based: SL on ``high + spread >= sl``, TP on
  ``low + spread <= tp``, with mirrored gap fills at ``open + spread``.
- If SL and TP are both touched in the same bar, SL wins (pessimistic).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from backend.engine.models import Bar, Order, OrderType, Position, Side


@dataclass(frozen=True, slots=True)
class OrderTrigger:
    order_id: int
    fill_price: float


@dataclass(frozen=True, slots=True)
class PositionExit:
    position_id: int
    exit_price: float
    reason: str


@dataclass(frozen=True, slots=True)
class BarEvaluation:
    triggers: tuple[OrderTrigger, ...]
    exits: tuple[PositionExit, ...]


def market_fill_price(bar_close: float, side: Side, spread: float) -> float:
    """Immediate market fill at the visible close (+spread for buys)."""
    return bar_close + spread if side is Side.LONG else bar_close


def visible_ask(bid: float, spread: float) -> float:
    return bid + spread


def _pending_price(order: Order, bar: Bar, spread: float) -> float | None:
    price = order.price
    if price is None:
        return None
    if order.side is Side.LONG:
        ask_open = bar.o + spread
        ask_low = bar.l + spread
        ask_high = bar.h + spread
        if order.type is OrderType.LIMIT:
            return min(price, ask_open) if ask_low <= price else None
        return max(price, ask_open) if ask_high >= price else None
    if order.type is OrderType.LIMIT:
        return max(price, bar.o) if bar.h >= price else None
    return min(price, bar.o) if bar.l <= price else None


def evaluate_pending(
    bar: Bar, orders: Iterable[Order], spread: float
) -> tuple[OrderTrigger, ...]:
    """Trigger resting LIMIT/STOP orders against one revealed bar."""
    triggers: list[OrderTrigger] = []
    for order in orders:
        fill = _pending_price(order, bar, spread)
        if fill is not None:
            triggers.append(OrderTrigger(order_id=order.id, fill_price=float(fill)))
    return tuple(triggers)


def _exit_for_position(
    position: Position, bar: Bar, spread: float
) -> PositionExit | None:
    sl_price: float | None = None
    tp_price: float | None = None
    if position.side is Side.LONG:
        if position.sl is not None and bar.l <= position.sl:
            sl_price = min(position.sl, bar.o)
        if position.tp is not None and bar.h >= position.tp:
            tp_price = max(position.tp, bar.o)
    else:
        ask_open = bar.o + spread
        if position.sl is not None and bar.h + spread >= position.sl:
            sl_price = max(position.sl, ask_open)
        if position.tp is not None and bar.l + spread <= position.tp:
            tp_price = min(position.tp, ask_open)
    if sl_price is not None:  # both touched -> SL wins
        return PositionExit(position_id=position.id, exit_price=sl_price, reason="sl")
    if tp_price is not None:
        return PositionExit(position_id=position.id, exit_price=tp_price, reason="tp")
    return None


def evaluate_protective(
    bar: Bar,
    positions: Sequence[Position],
    spread: float,
    skip_ids: Iterable[int] = (),
) -> tuple[PositionExit, ...]:
    """Evaluate SL/TP for positions that existed before this bar."""
    skipped = set(skip_ids)
    exits: list[PositionExit] = []
    for position in positions:
        if position.id in skipped:
            continue
        exit_ = _exit_for_position(position, bar, spread)
        if exit_ is not None:
            exits.append(exit_)
    return tuple(exits)


def evaluate_bar(
    bar: Bar,
    pending: Sequence[Order],
    positions: Sequence[Position],
    spread: float,
    skip_ids: Iterable[int] = (),
) -> BarEvaluation:
    """Full per-bar evaluation: pending triggers first, then protective exits."""
    return BarEvaluation(
        triggers=evaluate_pending(bar, pending, spread),
        exits=evaluate_protective(bar, positions, spread, skip_ids),
    )


def stop_out_exits(
    positions: Sequence[Position], bar: Bar, spread: float
) -> tuple[PositionExit, ...]:
    """Close every position at the bar close (bid for longs, ask for shorts)."""
    exits: list[PositionExit] = []
    for position in positions:
        price = bar.c + spread if position.side is Side.SHORT else bar.c
        exits.append(
            PositionExit(position_id=position.id, exit_price=price, reason="stop_out")
        )
    return tuple(exits)
