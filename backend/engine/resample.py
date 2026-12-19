"""Incremental base-bar -> higher-timeframe aggregation."""

from __future__ import annotations

from collections.abc import Iterable

from backend.engine.models import Bar, Candle
from backend.engine.timeframes import bucket_start


class IncrementalAggregator:
    """Builds the forming HTF candle and emits it once its bucket closes.

    Only revealed base bars are ever pushed, so the forming candle can never
    contain data beyond the cursor.
    """

    def __init__(self, tf_s: int, anchor_s: int = 0) -> None:
        if tf_s <= 0:
            raise ValueError("tf_s must be positive")
        self._tf_s = int(tf_s)
        self._anchor_s = int(anchor_s)
        self._forming: Candle | None = None

    @property
    def tf_s(self) -> int:
        return self._tf_s

    @property
    def anchor_s(self) -> int:
        return self._anchor_s

    @property
    def forming(self) -> Candle | None:
        return self._forming

    def push(self, bar: Bar) -> tuple[Candle | None, Candle | None]:
        """Add one base bar, returning ``(closed_candle, forming_candle)``."""
        bucket = bucket_start(bar.ts, self._tf_s, self._anchor_s)
        closed: Candle | None = None
        forming = self._forming
        if forming is not None and forming.t != bucket:
            closed = forming
            forming = None
        if forming is None:
            forming = Candle(t=bucket, o=bar.o, h=bar.h, l=bar.l, c=bar.c, v=bar.v)
        else:
            forming = Candle(
                t=forming.t,
                o=forming.o,
                h=max(forming.h, bar.h),
                l=min(forming.l, bar.l),
                c=bar.c,
                v=forming.v + bar.v,
            )
        self._forming = forming
        return closed, forming

    def seed_candle(self, candle: Candle | None) -> None:
        """Replace the forming candle with a pre-aggregated candle (bounded query)."""
        self._forming = candle

    def seed(self, bars: Iterable[Bar]) -> Candle | None:
        """Seed from base bars of the current bucket; returns the forming candle."""
        for bar in bars:
            self.push(bar)
        return self._forming
