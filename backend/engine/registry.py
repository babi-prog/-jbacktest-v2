"""In-memory replay session registry with LRU eviction, TTL and per-session locks."""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from backend.engine.replay import ReplaySession


@dataclass(slots=True)
class SessionEntry:
    """A registry slot. ``lock`` serialises all engine calls for one session."""

    session_id: str
    session: ReplaySession
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_used: float = 0.0


class SessionRegistry:
    """Thread-safe registry. At most ``max_sessions`` entries stay resident."""

    def __init__(
        self,
        max_sessions: int = 2,
        ttl_s: float = 1_800.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        if ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        self._max_sessions = int(max_sessions)
        self._ttl_s = float(ttl_s)
        self._clock = clock
        self._entries: dict[str, SessionEntry] = {}
        self._mutex = threading.Lock()

    def __len__(self) -> int:
        with self._mutex:
            return len(self._entries)

    def ids(self) -> list[str]:
        with self._mutex:
            return list(self._entries)

    def create(self, session: ReplaySession) -> str:
        """Register a session, purging expired entries and evicting the LRU."""
        with self._mutex:
            now = self._clock()
            self._purge_locked(now)
            while len(self._entries) >= self._max_sessions:
                oldest = min(self._entries.values(), key=lambda item: item.last_used)
                del self._entries[oldest.session_id]
            session_id = uuid.uuid4().hex
            self._entries[session_id] = SessionEntry(
                session_id=session_id, session=session, last_used=now
            )
            return session_id

    def entry(self, session_id: str) -> SessionEntry:
        """Return a live entry and mark it recently used."""
        with self._mutex:
            now = self._clock()
            self._purge_locked(now)
            entry = self._entries.get(session_id)
            if entry is None:
                raise KeyError(session_id)
            entry.last_used = now
            return entry

    def get(self, session_id: str) -> ReplaySession:
        return self.entry(session_id).session

    def delete(self, session_id: str) -> bool:
        with self._mutex:
            return self._entries.pop(session_id, None) is not None

    def purge(self) -> int:
        """Evict sessions idle longer than the TTL; returns the number removed."""
        with self._mutex:
            return self._purge_locked(self._clock())

    def _purge_locked(self, now: float) -> int:
        expired = [
            session_id
            for session_id, entry in self._entries.items()
            if now - entry.last_used > self._ttl_s
        ]
        for session_id in expired:
            del self._entries[session_id]
        return len(expired)
