"""Shared storage schema constants and hot-path records."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

CONVERTER_VERSION = "1.0.0"

# Canonical timeframe -> bar size in seconds.
TF_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
}

# Daily resampling anchor (UTC hour). Configurable in a later phase.
DAILY_ANCHOR_UTC_HOUR: int = 0


@dataclass(frozen=True, slots=True)
class SymbolMeta:
    """Sidecar metadata for one symbol parquet file (epoch seconds, UTC)."""

    symbol: str
    timeframe_s: int
    rows: int
    first_ts: int
    last_ts: int


@dataclass(slots=True)
class BarChunk:
    """Columnar OHLCV chunk. ``ts`` is int64 epoch seconds (UTC)."""

    ts: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    v: np.ndarray

    def __len__(self) -> int:
        return int(self.ts.size)

    @property
    def open(self) -> np.ndarray:
        return self.o

    @property
    def high(self) -> np.ndarray:
        return self.h

    @property
    def low(self) -> np.ndarray:
        return self.l

    @property
    def close(self) -> np.ndarray:
        return self.c

    @property
    def volume(self) -> np.ndarray:
        return self.v

    @classmethod
    def empty(cls) -> BarChunk:
        return cls(
            ts=np.zeros(0, dtype=np.int64),
            o=np.zeros(0, dtype=np.float64),
            h=np.zeros(0, dtype=np.float64),
            l=np.zeros(0, dtype=np.float64),
            c=np.zeros(0, dtype=np.float64),
            v=np.zeros(0, dtype=np.float64),
        )
