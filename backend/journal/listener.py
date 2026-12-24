"""EngineListener that persists trades immediately and buffers equity samples."""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any

from backend.engine.events import EngineListener
from backend.engine.models import EngineEvent, Trade
from backend.journal.repository import JournalRepository

EQUITY_BATCH_SIZE = 200
FLUSH_INTERVAL_S = 5.0
QUEUE_MAXSIZE = 1000


class JournalListener(EngineListener):
    """Writes journal data on a single background writer thread."""

    def __init__(
        self,
        repository: JournalRepository,
        session_id: str,
        symbol: str,
        start_ts: int,
        initial_balance: float,
        *,
        queue_maxsize: int = QUEUE_MAXSIZE,
        equity_batch_size: int = EQUITY_BATCH_SIZE,
        flush_interval_s: float = FLUSH_INTERVAL_S,
    ) -> None:
        self._repo = repository
        self._session_id = session_id
        self._symbol = symbol
        self._batch_size = max(1, int(equity_batch_size))
        self._flush_interval_s = float(flush_interval_s)
        self._queue: queue.Queue[tuple[Any, ...]] = queue.Queue(maxsize=queue_maxsize)
        self._q_lock = threading.Lock()
        self._eq_lock = threading.Lock()
        self._equity_buffer: list[tuple[int, float, float]] = []
        self._closed = False
        self._close_lock = threading.Lock()
        repository.ensure_session(session_id, symbol, start_ts, initial_balance)
        self._thread = threading.Thread(
            target=self._run, name=f"journal-writer-{session_id}", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------ listener API
    def on_trade_closed(self, trade: Trade) -> None:
        if self._closed:
            return
        self._enqueue(("trade", trade), is_trade=True)

    def on_equity_sample(self, ts: int, equity: float) -> None:
        if self._closed:
            return
        batch: list[tuple[int, float, float]] | None = None
        with self._eq_lock:
            self._equity_buffer.append((int(ts), float(equity), float(equity)))
            if len(self._equity_buffer) >= self._batch_size:
                batch = self._equity_buffer
                self._equity_buffer = []
        if batch is not None:
            self._enqueue(("equity", batch), is_trade=False)

    def on_event(self, event: EngineEvent) -> None:
        return None

    # -------------------------------------------------------------- lifecycle
    def flush(self) -> None:
        """Flush buffered equity and wait until queued writes are persisted."""
        if self._closed or not self._thread.is_alive():
            return
        barrier = threading.Event()
        self._enqueue(("barrier", barrier), is_trade=True)
        barrier.wait(timeout=30.0)

    def close(self) -> None:
        """Flush pending data and stop the writer thread."""
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
        self._enqueue(("stop",), is_trade=True)
        self._thread.join(timeout=30.0)

    # -------------------------------------------------------------- internals
    def _enqueue(self, item: tuple[Any, ...], *, is_trade: bool) -> None:
        while True:
            with self._q_lock:
                try:
                    self._queue.put_nowait(item)
                    return
                except queue.Full:
                    if self._drop_oldest_equity_locked():
                        continue
                    if not is_trade:
                        return
            # Queue holds only trades: block until the writer frees a slot.
            self._queue.put(item)
            return

    def _drop_oldest_equity_locked(self) -> bool:
        items: list[tuple[Any, ...]] = []
        dropped = False
        while True:
            try:
                current = self._queue.get_nowait()
            except queue.Empty:
                break
            if not dropped and current[0] == "equity":
                dropped = True
                continue
            items.append(current)
        for current in items:
            try:
                self._queue.put_nowait(current)
            except queue.Full:
                break
        return dropped

    def _take_equity(self) -> list[tuple[int, float, float]]:
        with self._eq_lock:
            batch = self._equity_buffer
            self._equity_buffer = []
        return batch

    def _write_equity(self, batch: list[tuple[int, float, float]]) -> None:
        if batch:
            self._repo.insert_equity_batch(self._session_id, batch)

    def _run(self) -> None:
        next_flush = time.monotonic() + self._flush_interval_s
        while True:
            timeout = max(0.0, next_flush - time.monotonic())
            try:
                item = self._queue.get(timeout=timeout)
            except queue.Empty:
                self._write_equity(self._take_equity())
                next_flush = time.monotonic() + self._flush_interval_s
                continue
            kind = item[0]
            try:
                if kind == "trade":
                    self._repo.insert_trade(self._session_id, self._symbol, item[1])
                elif kind == "equity":
                    self._write_equity(item[1])
                elif kind == "barrier":
                    self._write_equity(self._take_equity())
                    next_flush = time.monotonic() + self._flush_interval_s
                elif kind == "stop":
                    self._write_equity(self._take_equity())
                    return
            except Exception:
                logging.getLogger(__name__).exception("journal write failed: %s", kind)
            finally:
                if kind == "barrier":
                    item[1].set()
