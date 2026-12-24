"""Order book API: sizing, placement, modification and position management."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from backend.engine.bar_flow import (
    BarTriggers,
    apply_protective,
    apply_stop_out,
    open_position,
    trigger_pending,
)
from backend.engine.errors import OrderRejected, SessionFinished
from backend.engine.execution import market_fill_price
from backend.engine.ledger import Ledger
from backend.engine.models import (
    Bar,
    EngineEvent,
    Fill,
    Order,
    OrderType,
    Position,
    Side,
    Trade,
)
from backend.engine.sizing import OrderPlan, invalid_plan, plan_order
from backend.symbols import SymbolSpec

MAX_OPEN_POSITIONS = 20
MAX_PENDING_ORDERS = 20


class TradingDesk:
    """Mutable order/position bookkeeping and event routing for one session."""

    def __init__(
        self,
        spec: SymbolSpec,
        ledger: Ledger,
        emit_event: Callable[[EngineEvent], None],
        emit_fill: Callable[[Fill], None],
        emit_close: Callable[[Trade], None],
    ) -> None:
        self._spec = spec
        self._ledger = ledger
        self._emit_event = emit_event
        self._emit_fill = emit_fill
        self._emit_close = emit_close
        self._pending: list[Order] = []
        self._next_order_id = 1

    @property
    def pending_orders(self) -> list[Order]:
        return list(self._pending)

    # ------------------------------------------------------------- order API
    def preview_order(
        self,
        last_bar: Bar | None,
        side: Side,
        order_type: OrderType,
        entry_price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        risk_pct: float | None = None,
        qty: float | None = None,
    ) -> OrderPlan:
        entry, reason = self._resolve_entry(side, order_type, entry_price, last_bar)
        if entry is None:
            return invalid_plan(reason or "missing_price")
        return plan_order(
            spec=self._spec,
            side=side,
            entry_price=entry,
            sl=sl,
            tp=tp,
            qty=qty,
            risk_pct=risk_pct,
            balance=self._ledger.balance,
            free_margin=self._ledger.free_margin,
        )

    def place_order(
        self,
        last_bar: Bar | None,
        cursor_ts: int,
        finished: bool,
        side: Side,
        order_type: OrderType,
        entry_price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        risk_pct: float | None = None,
        qty: float | None = None,
    ) -> Order | Fill:
        if finished or last_bar is None:
            raise SessionFinished()
        plan = self.preview_order(
            last_bar, side, order_type, entry_price, sl, tp, risk_pct, qty
        )
        if not plan.valid:
            raise OrderRejected(plan.reason or "invalid_order")
        entry, _reason = self._resolve_entry(side, order_type, entry_price, last_bar)
        if entry is None:
            raise OrderRejected("missing_price")
        if order_type is OrderType.MARKET:
            return self._open_market(side, plan, entry, last_bar, cursor_ts, sl, tp)
        return self._place_pending(
            side, order_type, plan.qty, entry, sl, tp, cursor_ts, risk_pct
        )

    def modify_order(
        self,
        order_id: int,
        ts: int,
        price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
    ) -> Order:
        order = self._find_pending(order_id)
        new_price = float(price) if price is not None else order.price
        new_sl = sl if sl is not None else order.sl
        new_tp = tp if tp is not None else order.tp
        if new_price is None:
            raise OrderRejected("missing_price")
        plan = plan_order(
            spec=self._spec,
            side=order.side,
            entry_price=new_price,
            sl=new_sl,
            tp=new_tp,
            qty=None if order.risk_pct is not None else order.qty,
            risk_pct=order.risk_pct,
            balance=self._ledger.balance,
            free_margin=self._ledger.free_margin,
        )
        if not plan.valid:
            raise OrderRejected(plan.reason or "invalid_order")
        order.price = new_price
        order.sl = new_sl
        order.tp = new_tp
        order.qty = plan.qty
        self._emit_event(
            EngineEvent(
                "modify",
                ts,
                {"order_id": order.id, "price": new_price, "sl": new_sl, "tp": new_tp},
            )
        )
        return order

    def cancel_order(self, order_id: int, ts: int) -> Order:
        order = self._find_pending(order_id)
        self._pending.remove(order)
        self._emit_event(EngineEvent("cancel", ts, {"order_id": order.id}))
        return order

    def close_position(
        self, position_id: int, last_bar: Bar | None, ts: int
    ) -> Trade:
        position = self._ledger.get_position(position_id)
        if last_bar is None:
            raise SessionFinished()
        exit_price = last_bar.c
        if position.side is Side.SHORT:
            exit_price += self._spec.spread
        trade = self._ledger.close_position(position_id, exit_price, ts, "manual")
        self._emit_close(trade)
        return trade

    def modify_position(
        self,
        position_id: int,
        ts: int,
        sl: float | None = None,
        tp: float | None = None,
    ) -> Position:
        position = self._ledger.get_position(position_id)
        if sl is not None:
            if position.side is Side.LONG and sl >= position.entry_price:
                raise OrderRejected("invalid_sl")
            if position.side is Side.SHORT and sl <= position.entry_price:
                raise OrderRejected("invalid_sl")
        if tp is not None:
            if position.side is Side.LONG and tp <= position.entry_price:
                raise OrderRejected("invalid_tp")
            if position.side is Side.SHORT and tp >= position.entry_price:
                raise OrderRejected("invalid_tp")
        if sl is not None:
            position.sl = sl
        if tp is not None:
            position.tp = tp
        self._emit_event(
            EngineEvent(
                "modify",
                ts,
                {"position_id": position.id, "sl": position.sl, "tp": position.tp},
            )
        )
        return position

    # ------------------------------------------------------- bar-level events
    def trigger_pending(self, bar: Bar) -> BarTriggers:
        return trigger_pending(
            bar, self._pending, self._spec, self._ledger, self._emit_fill, self._emit_event
        )

    def apply_protective(self, bar: Bar, skip_ids: Iterable[int] = ()) -> list[Trade]:
        return apply_protective(bar, self._spec, self._ledger, self._emit_close, skip_ids)

    def apply_stop_out(self, bar: Bar) -> list[Trade]:
        return apply_stop_out(
            bar, self._spec, self._ledger, self._emit_close, self._emit_event
        )

    # --------------------------------------------------------------- internals
    def _resolve_entry(
        self,
        side: Side,
        order_type: OrderType,
        entry_price: float | None,
        last_bar: Bar | None,
    ) -> tuple[float | None, str | None]:
        if order_type is OrderType.MARKET:
            if last_bar is None:
                return None, "no_data"
            return market_fill_price(last_bar.c, side, self._spec.spread), None
        if entry_price is None:
            return None, "missing_price"
        return float(entry_price), None

    def _open_market(
        self,
        side: Side,
        plan: OrderPlan,
        entry: float,
        last_bar: Bar,
        cursor_ts: int,
        sl: float | None,
        tp: float | None,
    ) -> Fill:
        if len(self._ledger.positions) >= MAX_OPEN_POSITIONS:
            raise OrderRejected("max_positions")
        order_id = self._new_order_id()
        position = open_position(
            self._spec, self._ledger, side, plan.qty, entry, cursor_ts, sl, tp
        )
        self._ledger.mark(last_bar.c, cursor_ts)
        fill = Fill(
            order_id=order_id,
            position_id=position.id,
            side=side,
            qty=plan.qty,
            price=entry,
            ts=cursor_ts,
            kind="open",
        )
        self._emit_fill(fill)
        return fill

    def _place_pending(
        self,
        side: Side,
        order_type: OrderType,
        qty: float,
        entry: float,
        sl: float | None,
        tp: float | None,
        cursor_ts: int,
        risk_pct: float | None,
    ) -> Order:
        if len(self._pending) >= MAX_PENDING_ORDERS:
            raise OrderRejected("max_pending")
        order = Order(
            id=self._new_order_id(),
            side=side,
            type=order_type,
            qty=qty,
            price=entry,
            sl=sl,
            tp=tp,
            placed_ts=cursor_ts,
            risk_pct=risk_pct,
        )
        self._pending.append(order)
        return order

    def _find_pending(self, order_id: int) -> Order:
        for order in self._pending:
            if order.id == order_id:
                return order
        raise KeyError(order_id)

    def _new_order_id(self) -> int:
        order_id = self._next_order_id
        self._next_order_id += 1
        return order_id
