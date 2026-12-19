"""Shared synthetic data and request helpers for Phase 2 API tests."""

from __future__ import annotations

from factories import BASE_TS, Row, rows_from_ohlc, simple_rows
from fastapi.testclient import TestClient

_ROWS: list[Row] = []


def data() -> list[Row]:
    global _ROWS
    if not _ROWS:
        head = rows_from_ohlc(
            [(100.0, 100.5, 99.5, 100.0), (100.0, 100.2, 98.5, 99.0)], start_ts=BASE_TS
        )
        _ROWS = head + simple_rows(118, start_ts=BASE_TS + 120, start_price=200.0)
    return _ROWS


def agg(rows: list[Row]) -> dict[str, float]:
    return {
        "o": rows[0][1],
        "h": max(r[2] for r in rows),
        "l": min(r[3] for r in rows),
        "c": rows[-1][4],
        "v": sum(r[5] for r in rows),
    }


def create_session(client: TestClient, **overrides: object):
    body: dict[str, object] = {
        "symbol": "XAUUSD",
        "start_ts": "2024-03-01T08:00:00Z",
        "view_tf": "15m",
        "initial_balance": 10_000,
    }
    body.update(overrides)
    return client.post("/api/sessions", json=body)


def new_session(client: TestClient, **overrides: object) -> str:
    response = create_session(client, **overrides)
    assert response.status_code == 201, response.text
    return response.json()["session_id"]
