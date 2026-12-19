"""Order, position, account and trade endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.api.converters import (
    account_out,
    fill_out,
    order_out,
    position_out,
    preview_out,
    session_state_out,
    trade_out,
)
from backend.api.deps import RegistryDep, call_session
from backend.api.errors import ApiError
from backend.api.schemas import (
    AccountOut,
    OrderPatch,
    OrderRequest,
    OrderResultOut,
    OrderStateOut,
    PositionPatch,
    PositionStateOut,
    PreviewOut,
    SessionStateOut,
    StateOnlyOut,
    TradeCloseOut,
    TradeListOut,
)
from backend.engine.models import Fill, Order, Position, Trade
from backend.engine.replay import ReplaySession

router = APIRouter(prefix="/api", tags=["orders"])
MAX_TRADE_LIMIT = 1_000


def _place(
    session: ReplaySession, session_id: str, body: OrderRequest
) -> tuple[Order | Fill, SessionStateOut]:
    result = session.place_order(
        side=body.side,
        order_type=body.type,
        entry_price=body.entry_price,
        sl=body.sl,
        tp=body.tp,
        risk_pct=body.risk_pct,
        qty=body.qty,
    )
    return result, session_state_out(session_id, session)


@router.post("/sessions/{session_id}/orders/preview", response_model=PreviewOut)
async def preview_order(
    session_id: str,
    body: OrderRequest,
    registry: RegistryDep,
) -> PreviewOut:
    plan = await call_session(
        registry,
        session_id,
        lambda session: session.preview_order(
            side=body.side,
            order_type=body.type,
            entry_price=body.entry_price,
            sl=body.sl,
            tp=body.tp,
            risk_pct=body.risk_pct,
            qty=body.qty,
        ),
    )
    return preview_out(plan)


@router.post("/sessions/{session_id}/orders", response_model=OrderResultOut, status_code=201)
async def place_order(
    session_id: str,
    body: OrderRequest,
    registry: RegistryDep,
) -> OrderResultOut:
    result, state = await call_session(
        registry, session_id, lambda session: _place(session, session_id, body)
    )
    if isinstance(result, Fill):
        return OrderResultOut(fill=fill_out(result), state=state)
    return OrderResultOut(order=order_out(result), state=state)


def _modify_order(
    session: ReplaySession, session_id: str, order_id: int, body: OrderPatch
) -> tuple[Order, SessionStateOut]:
    order = session.modify_order(order_id, price=body.price, sl=body.sl, tp=body.tp)
    return order, session_state_out(session_id, session)


@router.patch("/sessions/{session_id}/orders/{order_id}", response_model=OrderStateOut)
async def patch_order(
    session_id: str,
    order_id: int,
    body: OrderPatch,
    registry: RegistryDep,
) -> OrderStateOut:
    order, state = await call_session(
        registry, session_id, lambda session: _modify_order(session, session_id, order_id, body)
    )
    return OrderStateOut(order=order_out(order), state=state)


def _cancel_order(
    session: ReplaySession, session_id: str, order_id: int
) -> SessionStateOut:
    session.cancel_order(order_id)
    return session_state_out(session_id, session)


@router.delete("/sessions/{session_id}/orders/{order_id}", response_model=StateOnlyOut)
async def delete_order(
    session_id: str,
    order_id: int,
    registry: RegistryDep,
) -> StateOnlyOut:
    state = await call_session(
        registry, session_id, lambda session: _cancel_order(session, session_id, order_id)
    )
    return StateOnlyOut(state=state)


def _close_position(
    session: ReplaySession, session_id: str, position_id: int
) -> tuple[Trade, SessionStateOut]:
    trade = session.close_position(position_id)
    return trade, session_state_out(session_id, session)


@router.post(
    "/sessions/{session_id}/positions/{position_id}/close", response_model=TradeCloseOut
)
async def close_position(
    session_id: str,
    position_id: int,
    registry: RegistryDep,
) -> TradeCloseOut:
    trade, state = await call_session(
        registry,
        session_id,
        lambda session: _close_position(session, session_id, position_id),
    )
    return TradeCloseOut(trade=trade_out(trade), state=state)


def _modify_position(
    session: ReplaySession,
    session_id: str,
    position_id: int,
    body: PositionPatch,
) -> tuple[Position, SessionStateOut]:
    position = session.modify_position(position_id, sl=body.sl, tp=body.tp)
    return position, session_state_out(session_id, session)


@router.patch(
    "/sessions/{session_id}/positions/{position_id}", response_model=PositionStateOut
)
async def patch_position(
    session_id: str,
    position_id: int,
    body: PositionPatch,
    registry: RegistryDep,
) -> PositionStateOut:
    position, state = await call_session(
        registry,
        session_id,
        lambda session: _modify_position(session, session_id, position_id, body),
    )
    return PositionStateOut(position=position_out(position), state=state)


@router.get("/sessions/{session_id}/account", response_model=AccountOut)
async def get_account(
    session_id: str, registry: RegistryDep
) -> AccountOut:
    return await call_session(
        registry, session_id, lambda session: account_out(session.account())
    )


def _trades_page(
    session: ReplaySession, limit: int, offset: int
) -> TradeListOut:
    newest_first = list(reversed(session.trades))
    page = newest_first[offset : offset + limit]
    return TradeListOut(
        items=[trade_out(trade) for trade in page], total=session.total_trades
    )


@router.get("/sessions/{session_id}/trades", response_model=TradeListOut)
async def list_trades(
    session_id: str,
    registry: RegistryDep,
    limit: int = 100,
    offset: int = 0,
) -> TradeListOut:
    if not 1 <= limit <= MAX_TRADE_LIMIT:
        raise ApiError(400, f"limit must be in 1..{MAX_TRADE_LIMIT}", "invalid_limit")
    if offset < 0:
        raise ApiError(400, "offset must be >= 0", "invalid_offset")
    return await call_session(
        registry, session_id, lambda session: _trades_page(session, limit, offset)
    )
