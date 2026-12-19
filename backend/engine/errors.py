"""Engine-level exceptions mapped to API error codes."""

from __future__ import annotations


class EngineError(Exception):
    """Base class for expected engine failures."""


class OrderRejected(EngineError):
    """An order/preview failed validation. ``reason`` is a stable error code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class SessionFinished(EngineError):
    """The cursor reached EOF; no further mutation is possible."""

    def __init__(self) -> None:
        super().__init__("session_finished")
