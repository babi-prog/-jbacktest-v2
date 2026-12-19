"""Step result container and accumulator shared by step/jump calls."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from backend.engine.models import (
    AccountSnapshot,
    Candle,
    EngineEvent,
    Fill,
    Order,
    Position,
    Trade,
)

if TYPE_CHECKING:
    from backend.engine.replay import ReplaySession

MAX_NEW_CLOSED = 500


@dataclass(slots=True)
class StepResult:
    """Everything one ``step``/``jump`` call produced."""

    cursor_ts: int
    advanced: int
    finished: bool
    candle: Candle | None
    new_closed: list[Candle]
    truncated: bool
    events: list[EngineEvent]
    account: AccountSnapshot
    positions: list[Position]
    pending_orders: list[Order]
    fills: list[Fill] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    partial: bool = False


class StepAccumulator:
    """Collects per-bar output while keeping memory bounded."""

    def __init__(self) -> None:
        self.advanced = 0
        self.closed_count = 0
        self.new_closed: deque[Candle] = deque(maxlen=MAX_NEW_CLOSED)
        self.truncated = False
        self.events: list[EngineEvent] = []
        self.fills: list[Fill] = []
        self.trades: list[Trade] = []

    def add_closed(self, candle: Candle) -> None:
        if len(self.new_closed) >= MAX_NEW_CLOSED:
            self.truncated = True
        self.new_closed.append(candle)
        self.closed_count += 1

    def finalize(self, session: ReplaySession, partial: bool = False) -> StepResult:
        return StepResult(
            cursor_ts=session.cursor_ts,
            advanced=self.advanced,
            finished=session.finished,
            candle=session.forming_candle,
            new_closed=list(self.new_closed),
            truncated=self.truncated,
            events=self.events,
            account=session.account(),
            positions=session.positions,
            pending_orders=session.pending_orders,
            fills=self.fills,
            trades=self.trades,
            partial=partial,
        )
