"""UTC market-session windows used for UI labels.

Windows (UTC): asia 00:00-07:00, london 07:00-12:00, newyork 12:00-21:00,
off 21:00-24:00. Weekends are always ``off``.
"""

from __future__ import annotations

import datetime as dt

ASIA = "asia"
LONDON = "london"
NEWYORK = "newyork"
OFF = "off"

_LONDON_OPEN_H = 7
_NEWYORK_OPEN_H = 12
_NEWYORK_CLOSE_H = 21


def session_of(ts: int) -> str:
    """Return the market session for an epoch-seconds UTC timestamp."""
    moment = dt.datetime.fromtimestamp(int(ts), tz=dt.UTC)
    if moment.weekday() >= 5:
        return OFF
    hour = moment.hour
    if hour < _LONDON_OPEN_H:
        return ASIA
    if hour < _NEWYORK_OPEN_H:
        return LONDON
    if hour < _NEWYORK_CLOSE_H:
        return NEWYORK
    return OFF
