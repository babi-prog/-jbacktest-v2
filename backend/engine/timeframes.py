"""Timeframe parsing and UTC bucket anchoring.

Anchor rules:
- Intraday timeframes (< 1 day) anchor at 00:00 UTC (epoch offset 0).
- Daily and multi-day timeframes anchor at ``DAILY_ANCHOR_UTC_HOUR`` (00:00 UTC).
- Weekly timeframes anchor at Monday 00:00 UTC (epoch 345600 = 1970-01-05).
"""

from __future__ import annotations

import re

from backend.store.schema import DAILY_ANCHOR_UTC_HOUR

_WEEK_ANCHOR_S = 345_600  # 1970-01-05T00:00:00Z, a Monday.
_UNIT_SECONDS: dict[str, int] = {
    "s": 1,
    "m": 60,
    "h": 3_600,
    "d": 86_400,
    "w": 604_800,
}
_TF_RE = re.compile(r"^\s*(\d+)\s*([smhdw])\s*$", re.IGNORECASE)
MIN_TF_S = 60
MAX_TF_S = 604_800


def parse_tf(value: str | int) -> int:
    """Parse ``"15m"``/``"4h"``/``"1d"``/``"1w"`` (or an int number of seconds)."""
    if isinstance(value, bool):
        raise ValueError(f"invalid timeframe: {value!r}")
    if isinstance(value, int):
        seconds = value
    else:
        match = _TF_RE.match(str(value))
        if not match:
            raise ValueError(f"invalid timeframe: {value!r}")
        seconds = int(match.group(1)) * _UNIT_SECONDS[match.group(2).lower()]
    if not MIN_TF_S <= seconds <= MAX_TF_S:
        raise ValueError(f"timeframe must be between {MIN_TF_S}s and {MAX_TF_S}s")
    return int(seconds)


def anchor_for(tf_s: int) -> int:
    """Return the UTC anchor offset (epoch seconds) used by ``bucket_start``."""
    if tf_s <= 0:
        raise ValueError("tf_s must be positive")
    if tf_s >= _UNIT_SECONDS["w"]:
        return _WEEK_ANCHOR_S
    if tf_s >= _UNIT_SECONDS["d"]:
        return DAILY_ANCHOR_UTC_HOUR * 3_600
    return 0


def bucket_start(ts: int, tf_s: int, anchor_s: int = 0) -> int:
    """Floor ``ts`` to the start of its ``tf_s`` bucket relative to ``anchor_s``."""
    if tf_s <= 0:
        raise ValueError("tf_s must be positive")
    return anchor_s + ((int(ts) - anchor_s) // tf_s) * tf_s


def bucket_end(ts: int, tf_s: int, anchor_s: int = 0) -> int:
    """Return the inclusive last second of the bucket containing ``ts``."""
    return bucket_start(ts, tf_s, anchor_s) + tf_s - 1
