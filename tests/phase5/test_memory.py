"""Slow memory test for the journal."""

from __future__ import annotations

import gc
import threading
import time
from pathlib import Path

import psutil
import pytest

from backend.engine.models import Side, Trade
from backend.journal.repository import JournalRepository

ROWS_EQ = 500_000
ROWS_TRADES = 50_000
MAX_DELTA_MB = 150.0


@pytest.mark.slow
def test_journal_memory(tmp_path: Path) -> None:
    gc.collect()
    process = psutil.Process()
    baseline = process.memory_info().rss
    peak = {"rss": baseline}
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            peak["rss"] = max(peak["rss"], process.memory_info().rss)
            time.sleep(0.02)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    try:
        repo = JournalRepository(tmp_path / "journal.db")
        repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
        # equity points in chunks
        chunk_size = 10_000
        for start in range(0, ROWS_EQ, chunk_size):
            count = min(chunk_size, ROWS_EQ - start)
            repo.insert_equity_batch(
                "s1", ((100 + i, 1000.0 + (i % 100) * 0.01) for i in range(start, start + count))
            )
        # trades in chunks
        def trade_iter():
            for i in range(ROWS_TRADES):
                yield Trade(
                    id=i + 1, side=Side.LONG if i % 2 == 0 else Side.SHORT,
                    qty=1.0, entry_ts=100 + i, entry_price=10.0, exit_ts=200 + i,
                    exit_price=11.0, exit_reason="manual", pnl_gross=1.0,
                    commission=0.1, pnl_net=0.9, r_multiple=1.0, risk_amount=5.0,
                    mae=0.1, mfe=0.2, bars_held=2,
                )

        repo.insert_trades_batch("s1", "XAUUSD", trade_iter(), chunk_size=5_000)
        # stats + equity + export
        stats = repo.stats("s1")
        assert stats["trades"] == ROWS_TRADES
        equity = repo.equity_series("s1", max_points=1500)
        assert len(equity) <= 1500
        exported = 0
        for chunk in repo.export_csv_iter("s1"):
            exported += chunk.count("\n")
        assert exported >= ROWS_TRADES
        repo.close()
        peak["rss"] = max(peak["rss"], process.memory_info().rss)
    finally:
        stop.set()
        sampler.join(timeout=5)

    delta_mb = (peak["rss"] - baseline) / (1024 * 1024)
    print(f"\nJOURNAL_PEAK_DELTA_MB={delta_mb:.1f}")
    assert delta_mb < MAX_DELTA_MB
