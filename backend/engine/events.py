"""Listener protocol for replay side effects (journal, websocket fan-out, ...)."""

from __future__ import annotations

from typing import Protocol

from backend.engine.models import EngineEvent, Trade


class EngineListener(Protocol):
    """Receives replay notifications. Implementations must not mutate the engine."""

    def on_trade_closed(self, trade: Trade) -> None: ...

    def on_equity_sample(self, ts: int, equity: float) -> None: ...

    def on_event(self, event: EngineEvent) -> None: ...


class NullListener:
    """No-op listener useful as a default and in tests."""

    def on_trade_closed(self, trade: Trade) -> None:
        return None

    def on_equity_sample(self, ts: int, equity: float) -> None:
        return None

    def on_event(self, event: EngineEvent) -> None:
        return None
