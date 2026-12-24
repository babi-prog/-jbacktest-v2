"""Listener tests."""

from __future__ import annotations

import threading
import time

from backend.engine.models import Side, Trade
from backend.journal.listener import JournalListener
from backend.journal.repository import JournalRepository


def _trade(index: int) -> Trade:
    return Trade(
        id=index, side=Side.LONG, qty=1.0, entry_ts=10 + index, entry_price=10.0,
        exit_ts=20 + index, exit_price=11.0, exit_reason="manual", pnl_gross=1.0,
        commission=0.1, pnl_net=0.9, r_multiple=1.0, risk_amount=5.0, mae=0.1,
        mfe=0.2, bars_held=2,
    )


def test_listener_flushes_trades_and_equity(repo: JournalRepository) -> None:
    listener = JournalListener(repo, "s1", "XAUUSD", 100, 1000.0, equity_batch_size=2)
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    for i in range(3):
        listener.on_equity_sample(100 + i, 1000.0 + i)
    listener.on_trade_closed(_trade(1))
    listener.flush()
    assert repo.list_trades("s1")[1] == 1
    assert len(repo.equity_series("s1", 1000)) == 3
    listener.close()


def test_listener_never_drops_trades_under_overflow(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    started = threading.Event()
    original = repo.insert_trade

    def slow(session_id, symbol, trade):
        started.set()
        time.sleep(2.0)
        return original(session_id, symbol, trade)

    repo.insert_trade = slow  # type: ignore[assignment]
    listener = JournalListener(
        repo, "s1", "XAUUSD", 100, 1000.0,
        queue_maxsize=2, equity_batch_size=2,
    )
    listener.on_trade_closed(_trade(1))
    assert started.wait(timeout=10)
    for i in range(10):
        listener.on_equity_sample(100 + i, 20.0 + i)
        listener.on_trade_closed(_trade(100 + i))
    listener.close()
    assert repo.list_trades("s1")[1] >= 11
    assert len(repo.equity_series("s1", 10000)) <= 15


def test_listener_survives_poison_write(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    original = repo.insert_trade
    calls = {"n": 0}

    def flaky(session_id, symbol, trade):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("poison write")
        return original(session_id, symbol, trade)

    repo.insert_trade = flaky  # type: ignore[assignment]
    listener = JournalListener(repo, "s1", "XAUUSD", 100, 1000.0)
    try:
        listener.on_trade_closed(_trade(1))
        listener.on_trade_closed(_trade(2))
        listener.flush()
        assert repo.list_trades("s1")[1] == 1
    finally:
        listener.close()
