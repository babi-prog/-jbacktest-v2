"""Pydantic response converters shared by API routes and WebSocket handlers."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from backend.api.schemas import (
    AccountOut,
    CandleOut,
    EventOut,
    FillOut,
    OrderOut,
    PositionOut,
    PreviewOut,
    SessionStateOut,
    StepResponseOut,
    SymbolOut,
    SymbolSpecOut,
    TradeOut,
)
from backend.engine.models import (
    AccountSnapshot,
    Candle,
    EngineEvent,
    Fill,
    Order,
    Position,
    Trade,
)
from backend.engine.results import StepResult
from backend.engine.sizing import OrderPlan
from backend.store.schema import SymbolMeta
from backend.symbols import SymbolSpec

if TYPE_CHECKING:
    from backend.engine.replay import ReplaySession


def candle_out(candle: Candle) -> CandleOut:
    return CandleOut(t=candle.t, o=candle.o, h=candle.h, l=candle.l, c=candle.c, v=candle.v)


def account_out(snapshot: AccountSnapshot) -> AccountOut:
    return AccountOut.model_validate(snapshot)


def position_out(position: Position) -> PositionOut:
    return PositionOut.model_validate(position)


def order_out(order: Order) -> OrderOut:
    return OrderOut.model_validate(order)


def trade_out(trade: Trade) -> TradeOut:
    return TradeOut.model_validate(trade)


def fill_out(fill: Fill) -> FillOut:
    return FillOut.model_validate(fill)


def event_out(event: EngineEvent) -> EventOut:
    return EventOut(type=event.type, ts=event.ts, payload=event.payload)


def preview_out(plan: OrderPlan) -> PreviewOut:
    return PreviewOut(
        qty=plan.qty,
        risk_amount=plan.risk_amount,
        reward_amount=plan.reward_amount,
        rr=plan.rr,
        margin=plan.margin,
        valid=plan.valid,
        reason=plan.reason,
    )


def symbol_out(meta: SymbolMeta, spec: SymbolSpec) -> SymbolOut:
    return SymbolOut(
        symbol=meta.symbol,
        timeframe_s=meta.timeframe_s,
        rows=meta.rows,
        first_ts=meta.first_ts,
        last_ts=meta.last_ts,
        spec=SymbolSpecOut(
            contract_size=spec.contract_size,
            tick_size=spec.tick_size,
            decimals=spec.decimals,
            lot_step=spec.lot_step,
            min_lot=spec.min_lot,
            max_lot=spec.max_lot,
            spread=spec.spread,
            leverage=spec.leverage,
        ),
    )


def session_state_out(session_id: str, session: ReplaySession) -> SessionStateOut:
    return SessionStateOut(
        session_id=session_id,
        symbol=session.symbol,
        base_tf_s=session.base_tf_s,
        view_tf_s=session.view_tf_s,
        cursor_ts=session.cursor_ts,
        finished=session.finished,
        market_session=session.market_session,
        account=account_out(session.account()),
        positions=[position_out(item) for item in session.positions],
        pending_orders=[order_out(item) for item in session.pending_orders],
    )


def step_response_out(result: StepResult) -> StepResponseOut:
    return StepResponseOut(
        cursor_ts=result.cursor_ts,
        advanced=result.advanced,
        finished=result.finished,
        candle=candle_out(result.candle) if result.candle is not None else None,
        new_closed=[candle_out(candle) for candle in result.new_closed],
        truncated=result.truncated,
        events=[event_out(event) for event in result.events],
        account=account_out(result.account),
        positions=[position_out(item) for item in result.positions],
        pending_orders=[order_out(item) for item in result.pending_orders],
        partial=result.partial,
    )


def resolve_start_ts(value: int | str) -> int:
    """Accept epoch seconds or an ISO-8601 string (naive means UTC)."""
    if isinstance(value, bool):
        raise ValueError("invalid start_ts")
    if isinstance(value, int):
        return int(value)
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    moment = dt.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.UTC)
    return int(moment.timestamp())
