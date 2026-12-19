"""Hot-path records and enums shared by the replay engine and API layer.

All timestamps are int epoch SECONDS in UTC. Prices are in quote currency.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Side(StrEnum):
    LONG = "long"
    SHORT = "short"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


@dataclass(frozen=True, slots=True)
class Bar:
    """One revealed base bar. ``ts`` is the bar's OPEN time."""

    ts: int
    o: float
    h: float
    l: float
    c: float
    v: float


@dataclass(frozen=True, slots=True)
class Candle:
    """Aggregated OHLCV candle. ``t`` is the bucket OPEN time."""

    t: int
    o: float
    h: float
    l: float
    c: float
    v: float


@dataclass(slots=True)
class Order:
    """A pending LIMIT/STOP order (market orders never rest as pending)."""

    id: int
    side: Side
    type: OrderType
    qty: float
    price: float | None
    sl: float | None
    tp: float | None
    placed_ts: int
    risk_pct: float | None


@dataclass(slots=True)
class Position:
    """An open position. MAE/MFE are non-negative magnitudes in price units."""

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
    bars_held: int = 0


@dataclass(frozen=True, slots=True)
class Trade:
    """A closed position with net PnL and R-multiple."""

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


@dataclass(frozen=True, slots=True)
class Fill:
    """An execution. ``kind`` is ``open`` or ``close``."""

    order_id: int | None
    position_id: int
    side: Side
    qty: float
    price: float
    ts: int
    kind: str


@dataclass(frozen=True, slots=True)
class EngineEvent:
    """A replay event. ``type`` is fill|close|cancel|stop_out|modify."""

    type: str
    ts: int
    payload: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    """Point-in-time account state. ``margin_level`` is a percentage."""

    balance: float
    equity: float
    floating_pnl: float
    realized_pnl: float
    used_margin: float
    free_margin: float
    margin_level: float | None
