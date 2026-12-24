"""Pending triggers recheck margin and the 20-position limit at fill time."""

from __future__ import annotations

from backend.engine.bar_flow import trigger_pending
from backend.engine.ledger import Ledger
from backend.engine.models import Bar, EngineEvent, Fill, Order, OrderType, Side
from backend.symbols import SymbolSpec

SPEC = SymbolSpec(
    symbol="XAUUSD", contract_size=100.0, tick_size=0.01, spread=0.3,
    leverage=100.0, decimals=2,
)
BAR = Bar(ts=1_700_000_000, o=100.0, h=100.5, l=99.5, c=100.0, v=1.0)


def _pending(order_id: int = 1) -> Order:
    return Order(
        id=order_id, side=Side.LONG, type=OrderType.LIMIT, qty=1.0,
        price=100.0, sl=None, tp=None, placed_ts=BAR.ts - 60, risk_pct=None,
    )


def _run(ledger: Ledger) -> tuple[list[Fill], list[EngineEvent], list[Order]]:
    fills: list[Fill] = []
    events: list[EngineEvent] = []
    pending = [_pending()]
    result = trigger_pending(BAR, pending, SPEC, ledger, fills.append, events.append)
    assert result.fills == tuple(fills)
    return fills, events, pending


def test_trigger_rejected_when_margin_exceeds_free_margin() -> None:
    # Fill at 100.0 needs margin 1.0 * 100 * 100.0 / 100 = 100.0 > 50.0.
    ledger = Ledger(SPEC, 50.0)
    fills, events, pending = _run(ledger)
    assert fills == []
    assert ledger.positions == []
    assert pending == []
    assert [event.type for event in events] == ["order_rejected"]
    assert events[0].payload == {"order_id": 1, "reason": "max_positions_or_margin"}


def test_trigger_rejected_at_max_open_positions() -> None:
    ledger = Ledger(SPEC, 1_000_000.0)
    for _ in range(20):
        ledger.open_position(
            side=Side.LONG, qty=0.01, entry_price=100.0, ts=BAR.ts - 60,
            sl=None, tp=None, risk_amount=0.0, margin=1.0,
        )
    fills, events, pending = _run(ledger)
    assert fills == []
    assert len(ledger.positions) == 20
    assert pending == []
    assert [event.type for event in events] == ["order_rejected"]


def test_trigger_fills_when_margin_and_position_limits_allow() -> None:
    ledger = Ledger(SPEC, 1_000.0)
    fills, events, pending = _run(ledger)
    assert len(fills) == 1
    assert len(ledger.positions) == 1
    assert pending == []
    assert events == []
