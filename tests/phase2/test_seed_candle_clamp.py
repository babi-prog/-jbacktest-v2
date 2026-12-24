"""Seed candle excludes pre-session bars when a session starts mid-bucket."""

from __future__ import annotations

from pathlib import Path

from factories import BASE_TS, rows_from_ohlc, write_symbol_parquet

from backend.engine.replay import ReplaySession
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec


def test_seed_candle_clamped_to_session_start(tmp_path: Path, xau_spec: SymbolSpec) -> None:
    # Five extreme pre-session bars, then the first in-session bar at +300s.
    ohlc = [(100.0, 999.0, 1.0, 100.0)] * 5 + [(100.0, 101.0, 99.0, 100.5)] * 10
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", rows_from_ohlc(ohlc))
    store = ParquetStore(data_dir)
    try:
        session = ReplaySession(store, xau_spec, "XAUUSD", BASE_TS + 300, 900, 1_000.0)
        forming = session.forming_candle
        assert forming is not None
        assert forming.h == 101.0
        assert forming.l == 99.0
        # Reseeding on a timeframe switch applies the same clamp.
        session.set_view_tf(3600)
        forming = session.forming_candle
        assert forming is not None
        assert forming.h == 101.0
        assert forming.l == 99.0
    finally:
        store.close()
