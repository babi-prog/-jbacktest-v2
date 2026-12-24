"""Replay side-effect routing: step event capture and listener fan-out."""

from __future__ import annotations

from collections.abc import Iterable

from backend.engine.events import EngineListener
from backend.engine.ledger import Ledger
from backend.engine.models import EngineEvent, Fill, Trade
from backend.engine.results import StepAccumulator


class SessionEmitter:
    """Sends replay notifications to the active step accumulator and listeners."""

    def __init__(
        self, ledger: Ledger, listeners: Iterable[EngineListener] | None
    ) -> None:
        self._ledger = ledger
        self._listeners = list(listeners) if listeners else []
        self._active_acc: StepAccumulator | None = None

    def add_listener(self, listener: EngineListener) -> None:
        self._listeners.append(listener)

    def begin(self, acc: StepAccumulator) -> None:
        self._active_acc = acc

    def end(self) -> None:
        self._active_acc = None

    def event(self, event: EngineEvent) -> None:
        if self._active_acc is not None:
            self._active_acc.events.append(event)
        for listener in self._listeners:
            listener.on_event(event)

    def fill(self, fill: Fill) -> None:
        self.event(
            EngineEvent(
                "fill",
                fill.ts,
                {
                    "order_id": fill.order_id,
                    "position_id": fill.position_id,
                    "side": fill.side.value,
                    "qty": fill.qty,
                    "price": fill.price,
                    "kind": fill.kind,
                },
            )
        )
        self.sample(fill.ts)

    def close(self, trade: Trade) -> None:
        self.event(EngineEvent("close", trade.exit_ts, _trade_payload(trade)))
        for listener in self._listeners:
            listener.on_trade_closed(trade)
        self.sample(trade.exit_ts)

    def sample(self, ts: int) -> None:
        self._ledger.record_equity_sample(ts)
        equity = self._ledger.equity
        for listener in self._listeners:
            listener.on_equity_sample(ts, equity)


def _trade_payload(trade: Trade) -> dict[str, object]:
    return {
        "trade_id": trade.id,
        "side": trade.side.value,
        "qty": trade.qty,
        "entry_price": trade.entry_price,
        "exit_price": trade.exit_price,
        "exit_reason": trade.exit_reason,
        "pnl_net": trade.pnl_net,
        "r_multiple": trade.r_multiple,
    }
