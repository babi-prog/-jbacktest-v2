"""Pydantic v2 request/response models and engine -> API converters."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.engine.models import OrderType, Side


# ------------------------------------------------------------------ requests
class CreateSessionRequest(BaseModel):
    symbol: str
    start_ts: int | str
    view_tf: str = "15m"
    initial_balance: float = 10_000.0
    leverage: int | None = None


class StepRequest(BaseModel):
    n: int = Field(default=1, ge=1, le=5_000)
    unit: Literal["base", "view"] = "base"


class JumpRequest(BaseModel):
    to_ts: int


class ViewTfPatch(BaseModel):
    view_tf: str


class OrderRequest(BaseModel):
    side: Side
    type: OrderType = OrderType.MARKET
    entry_price: float | None = None
    sl: float | None = None
    tp: float | None = None
    risk_pct: float | None = None
    qty: float | None = None


class OrderPatch(BaseModel):
    price: float | None = None
    sl: float | None = None
    tp: float | None = None


class PositionPatch(BaseModel):
    sl: float | None = None
    tp: float | None = None


# ----------------------------------------------------------------- responses
class HealthOut(BaseModel):
    status: str
    version: str


class SymbolSpecOut(BaseModel):
    contract_size: float
    tick_size: float
    decimals: int
    lot_step: float
    min_lot: float
    max_lot: float
    spread: float
    leverage: float


class SymbolOut(BaseModel):
    symbol: str
    timeframe_s: int
    rows: int
    first_ts: int
    last_ts: int
    spec: SymbolSpecOut


class CandleOut(BaseModel):
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    balance: float
    equity: float
    floating_pnl: float
    realized_pnl: float
    used_margin: float
    free_margin: float
    margin_level: float | None


class PositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    side: Side
    qty: float
    entry_price: float
    entry_ts: int
    sl: float | None
    tp: float | None
    commission_paid: float
    risk_amount: float
    mae: float
    mfe: float
    margin: float


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    side: Side
    type: OrderType
    qty: float
    price: float | None
    sl: float | None
    tp: float | None
    placed_ts: int
    risk_pct: float | None


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    side: Side
    qty: float
    entry_ts: int
    entry_price: float
    exit_ts: int
    exit_price: float
    exit_reason: str
    pnl_gross: float
    commission: float
    pnl_net: float
    r_multiple: float | None
    risk_amount: float
    mae: float
    mfe: float
    bars_held: int


class FillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: int | None
    position_id: int
    side: Side
    qty: float
    price: float
    ts: int
    kind: str


class EventOut(BaseModel):
    type: str
    ts: int
    payload: dict[str, object]


class SessionStateOut(BaseModel):
    session_id: str
    symbol: str
    base_tf_s: int
    view_tf_s: int
    cursor_ts: int
    finished: bool
    market_session: str
    account: AccountOut
    positions: list[PositionOut]
    pending_orders: list[OrderOut]


class StepResponseOut(BaseModel):
    cursor_ts: int
    advanced: int
    finished: bool
    candle: CandleOut | None
    new_closed: list[CandleOut]
    truncated: bool
    events: list[EventOut]
    account: AccountOut
    positions: list[PositionOut]
    pending_orders: list[OrderOut]
    partial: bool = False


class PreviewOut(BaseModel):
    qty: float
    risk_amount: float
    reward_amount: float | None
    rr: float | None
    margin: float
    valid: bool
    reason: str | None


class OrderResultOut(BaseModel):
    order: OrderOut | None = None
    fill: FillOut | None = None
    state: SessionStateOut


class OrderStateOut(BaseModel):
    order: OrderOut
    state: SessionStateOut


class StateOnlyOut(BaseModel):
    state: SessionStateOut


class TradeCloseOut(BaseModel):
    trade: TradeOut
    state: SessionStateOut


class PositionStateOut(BaseModel):
    position: PositionOut
    state: SessionStateOut


class TradeListOut(BaseModel):
    items: list[TradeOut]
    total: int


class CandleListOut(BaseModel):
    candles: list[CandleOut]
    has_more: bool


# ------------------------------------------------------------------- journal
class JournalTradeOut(BaseModel):
    id: int
    session_id: str
    engine_trade_id: int
    symbol: str
    side: Side
    qty: float
    entry_ts: int
    entry_price: float
    exit_ts: int
    exit_price: float
    exit_reason: str
    pnl_gross: float
    commission: float
    pnl_net: float
    r_multiple: float | None
    risk_amount: float
    mae: float
    mfe: float
    bars_held: int
    notes: str = ""
    tags: list[str] = Field(default_factory=list)


class JournalTradeListOut(BaseModel):
    items: list[JournalTradeOut]
    total: int


class JournalTradePatch(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)
    tags: list[Annotated[str, Field(max_length=24)]] | None = Field(
        default=None, max_length=10
    )


class JournalSessionOut(BaseModel):
    id: str
    symbol: str
    start_ts: int
    initial_balance: float
    created_at: int
    trade_count: int
    net_pnl: float


class SideStatsOut(BaseModel):
    trades: int
    win_rate: float
    net_pnl: float


class JournalStatsOut(BaseModel):
    trades: int
    wins: int
    losses: int
    win_rate: float
    net_pnl: float
    gross_profit: float
    gross_loss: float
    profit_factor: float | None
    expectancy: float
    avg_win: float
    avg_loss: float
    avg_r: float | None
    best_trade: float
    worst_trade: float
    max_drawdown_abs: float
    max_drawdown_pct: float
    max_consecutive_wins: int
    max_consecutive_losses: int
    avg_bars_held: float
    long_stats: SideStatsOut
    short_stats: SideStatsOut


class EquityPointOut(BaseModel):
    t: int
    equity: float
    balance: float
    dd_pct: float


class JournalEquityOut(BaseModel):
    points: list[EquityPointOut]
