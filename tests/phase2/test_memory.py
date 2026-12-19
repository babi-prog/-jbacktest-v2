"""Slow memory test: stepping 200k bars from a 2M-bar parquet stays in RSS budget."""

from __future__ import annotations

import gc
import threading
import time
from pathlib import Path

import psutil
import pytest
from factories import BASE_TS, write_large_symbol

from backend.engine.replay import ReplaySession
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec

ROWS = 2_000_000
STEP_BARS = 200_000
MAX_DELTA_MB = 250.0


@pytest.mark.slow
def test_step_200k_bars_peak_rss_under_budget(
    tmp_path: Path, xau_spec: SymbolSpec
) -> None:
    data_dir = tmp_path / "data"
    write_large_symbol(data_dir, "XAUUSD", rows=ROWS)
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
        with ParquetStore(data_dir) as store:
            session = ReplaySession(
                store, xau_spec, "XAUUSD", BASE_TS, 900, 10_000.0
            )
            result = session.step(STEP_BARS, "base")
            peak["rss"] = max(peak["rss"], process.memory_info().rss)
            assert result.advanced == STEP_BARS
            assert result.finished is False
            assert result.cursor_ts == BASE_TS + STEP_BARS * 60
            assert result.truncated is True
            assert len(result.new_closed) == 500
            assert session.cursor_ts == result.cursor_ts
    finally:
        stop.set()
        sampler.join(timeout=5)

    peak_mb = peak["rss"] / (1024 * 1024)
    baseline_mb = baseline / (1024 * 1024)
    delta_mb = peak_mb - baseline_mb
    print(
        f"\nPEAK_RSS_MB={peak_mb:.1f} BASELINE_RSS_MB={baseline_mb:.1f} "
        f"DELTA_MB={delta_mb:.1f} ROWS={ROWS} STEP_BARS={STEP_BARS}"
    )
    assert delta_mb < MAX_DELTA_MB, (
        f"peak RSS delta {delta_mb:.1f} MB exceeds {MAX_DELTA_MB} MB"
    )
