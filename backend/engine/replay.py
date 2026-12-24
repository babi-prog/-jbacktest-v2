"""Deterministic bar-by-bar replay orchestrator.

No look-ahead: the session only ever consumes bars from ``CandleCursor`` and
only seeds the forming view candle from data with ``ts <= cursor_ts``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from backend.engine.cursor import CandleCursor
from backend.engine.errors import SessionFinished
from backend.engine.events import EngineListener
from backend.engine.ledger import Ledger
from backend.engine.market_sessions import session_of
from backend.engine.models import (
    AccountSnapshot,
    Bar,
    Candle,
    Fill,
    Order,
    OrderType,
    Position,
    Side,
    Trade,
)
from backend.engine.resample import IncrementalAggregator
from backend.engine.results import StepAccumulator, StepResult
from backend.engine.session_emitter import SessionEmitter
from backend.engine.sizing import OrderPlan
from backend.engine.timeframes import anchor_for, bucket_start
from backend.engine.trading import TradingDesk
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec

JUMP_BAR_CAP = 100_000
EQUITY_SAMPLE_EVERY = 60


class ReplaySession:
    """One symbol replay: cursor + aggregation + ledger + trading desk."""

    def __init__(
        self,
        store: ParquetStore,
        spec: SymbolSpec,
        symbol: str,
        start_ts: int,
        view_tf_s: int,
        initial_balance: float,
        leverage: float | None = None,
        listeners: Iterable[EngineListener] | None = None,
        chunk_rows: int = 20_000,
    ) -> None:
        self._store = store
        self._symbol = symbol
        self._spec = replace(spec, leverage=float(leverage)) if leverage is not None else spec
        self._base_tf_s = int(store.meta(symbol).timeframe_s)
        if self._base_tf_s <= 0:
            raise ValueError(f"{symbol}: missing base timeframe metadata")
        self._view_tf_s = int(view_tf_s)
        if self._view_tf_s < self._base_tf_s or self._view_tf_s % self._base_tf_s != 0:
            raise ValueError(f"view timeframe {view_tf_s} is not a multiple of {self._base_tf_s}")
        self._start_ts = int(start_ts)
        self._cursor = CandleCursor(store, symbol, self._start_ts, chunk_rows=chunk_rows)
        self._ledger = Ledger(self._spec, initial_balance)
        self._aggregator = IncrementalAggregator(self._view_tf_s, anchor_for(self._view_tf_s))
        self._bar_index = 0
        self._last_bar: Bar | None = None
        self._finished = False
        self._emitter = SessionEmitter(self._ledger, listeners)
        self._desk = TradingDesk(
            self._spec,
            self._ledger,
            emit_event=self._emitter.event,
            emit_fill=self._emitter.fill,
            emit_close=self._emitter.close,
        )
        self._reveal_first()

    # ------------------------------------------------------------------ state
    @property
    def symbol(self) -> str:
        return self._symbol

    @property
    def spec(self) -> SymbolSpec:
        return self._spec

    @property
    def base_tf_s(self) -> int:
        return self._base_tf_s

    @property
    def view_tf_s(self) -> int:
        return self._view_tf_s

    @property
    def start_ts(self) -> int:
        return self._start_ts

    @property
    def cursor_ts(self) -> int:
        return self._last_bar.ts if self._last_bar is not None else self._start_ts

    @property
    def next_ts(self) -> int | None:
        return self._cursor.peek_ts()

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def market_session(self) -> str:
        return session_of(self.cursor_ts)

    @property
    def forming_candle(self) -> Candle | None:
        return self._aggregator.forming

    @property
    def positions(self) -> list[Position]:
        return self._ledger.positions

    @property
    def pending_orders(self) -> list[Order]:
        return self._desk.pending_orders

    @property
    def trades(self) -> list[Trade]:
        return self._ledger.trades

    @property
    def total_trades(self) -> int:
        return self._ledger.total_trades

    @property
    def last_bar(self) -> Bar | None:
        return self._last_bar

    def account(self) -> AccountSnapshot:
        return self._ledger.account()

    def add_listener(self, listener: EngineListener) -> None:
        """Attach a listener after construction (used once the session id is known)."""
        self._emitter.add_listener(listener)

    # ------------------------------------------------------------------- step
    def step(self, n: int = 1, unit: str = "base") -> StepResult:
        """Advance ``n`` base bars or ``n`` view buckets (whichever ``unit`` says)."""
        if n < 1:
            raise ValueError("n must be >= 1")
        if unit not in ("base", "view"):
            raise ValueError("unit must be 'base' or 'view'")
        acc = StepAccumulator()
        if self._finished:
            return acc.finalize(self)
        if unit == "base":
            for _ in range(int(n)):
                if not self._step_one(acc):
                    break
            return acc.finalize(self)
        target = acc.closed_count + int(n)
        while acc.closed_count < target and not self._finished and acc.advanced < JUMP_BAR_CAP:
            if not self._step_one(acc):
                break
        partial = acc.closed_count < target and not self._finished
        return acc.finalize(self, partial=partial)

    def jump_to(self, ts: int) -> StepResult:
        """Advance forward until ``cursor_ts >= ts`` (capped at 100k bars)."""
        if int(ts) <= self.cursor_ts:
            raise ValueError("jump target must be after the current cursor")
        acc = StepAccumulator()
        partial = False
        while self.cursor_ts < int(ts):
            if acc.advanced >= JUMP_BAR_CAP:
                partial = True
                break
            if not self._step_one(acc):
                break
        return acc.finalize(self, partial=partial)

    def _step_one(self, acc: StepAccumulator) -> bool:
        bar = self._cursor.next()
        if bar is None:
            self._finished = True
            return False
        self._bar_index += 1
        self._last_bar = bar
        self._emitter.begin(acc)
        try:
            closed, _forming = self._aggregator.push(bar)
            if closed is not None:
                acc.add_closed(closed)
            triggers = self._desk.trigger_pending(bar)
            acc.fills.extend(triggers.fills)
            self._ledger.track_excursions(bar, skip_ids=triggers.opened_ids)
            acc.trades.extend(self._desk.apply_protective(bar, triggers.opened_ids))
            self._ledger.mark(bar.c, bar.ts)
            if self._bar_index % EQUITY_SAMPLE_EVERY == 0:
                self._emitter.sample(bar.ts)
            acc.trades.extend(self._desk.apply_stop_out(bar))
        finally:
            self._emitter.end()
        acc.advanced += 1
        return True

    # ---------------------------------------------------------------- orders
    def preview_order(
        self,
        side: Side,
        order_type: OrderType,
        entry_price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        risk_pct: float | None = None,
        qty: float | None = None,
    ) -> OrderPlan:
        return self._desk.preview_order(
            self._last_bar, side, order_type, entry_price, sl, tp, risk_pct, qty
        )

    def place_order(
        self, side: Side, order_type: OrderType,
        entry_price: float | None = None, sl: float | None = None,
        tp: float | None = None, risk_pct: float | None = None,
        qty: float | None = None,
    ) -> Order | Fill:
        return self._desk.place_order(
            self._last_bar, self.cursor_ts, self._finished, side, order_type,
            entry_price, sl, tp, risk_pct, qty,
        )

    def _require_active(self) -> None:
        if self._finished:
            raise SessionFinished()

    def modify_order(
        self, order_id: int, price: float | None = None,
        sl: float | None = None, tp: float | None = None,
    ) -> Order:
        self._require_active()
        return self._desk.modify_order(order_id, self.cursor_ts, price=price, sl=sl, tp=tp)

    def cancel_order(self, order_id: int) -> Order:
        self._require_active()
        return self._desk.cancel_order(order_id, self.cursor_ts)

    def close_position(self, position_id: int) -> Trade:
        self._require_active()
        return self._desk.close_position(position_id, self._last_bar, self.cursor_ts)

    def modify_position(
        self, position_id: int, sl: float | None = None, tp: float | None = None
    ) -> Position:
        self._require_active()
        return self._desk.modify_position(position_id, self.cursor_ts, sl=sl, tp=tp)

    # ------------------------------------------------------------- internals
    def _reveal_first(self) -> None:
        bar = self._cursor.next()
        if bar is None:
            self._finished = True
            return
        self._last_bar = bar
        self._bar_index = 1
        self._aggregator.push(bar)
        self._seed_aggregator()
        self._ledger.mark(bar.c, bar.ts)

    def _seed_aggregator(self) -> None:
        if self._last_bar is None:
            return
        anchor = anchor_for(self._view_tf_s)
        start = max(bucket_start(self._last_bar.ts, self._view_tf_s, anchor), self._start_ts)
        chunk = self._store.query_resampled(
            self._symbol, self._view_tf_s, start, self._last_bar.ts, limit=1, anchor_s=anchor
        )
        if len(chunk) == 0:
            return
        index = len(chunk) - 1
        self._aggregator.seed_candle(
            Candle(
                t=int(chunk.ts[index]), o=float(chunk.o[index]), h=float(chunk.h[index]),
                l=float(chunk.l[index]), c=float(chunk.c[index]), v=float(chunk.v[index]),
            )
        )

    def set_view_tf(self, tf_s: int) -> None:
        """Switch the view timeframe and reseed the forming candle at the cursor."""
        tf_s = int(tf_s)
        if tf_s < self._base_tf_s or tf_s % self._base_tf_s != 0:
            raise ValueError(f"view timeframe {tf_s} is not a multiple of {self._base_tf_s}")
        if tf_s == self._view_tf_s:
            return
        self._view_tf_s = tf_s
        self._aggregator = IncrementalAggregator(tf_s, anchor_for(tf_s))
        self._seed_aggregator()
