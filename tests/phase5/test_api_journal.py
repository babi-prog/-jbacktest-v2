"""Journal API tests."""

from __future__ import annotations

import time

from api_helpers import new_session


def _make_trade(client, sid: str) -> None:
    client.post(f"/api/sessions/{sid}/step", json={"n": 1})
    order = client.post(
        f"/api/sessions/{sid}/orders",
        json={"side": "long", "type": "market", "qty": 0.1},
    ).json()
    pid = order["fill"]["position_id"]
    client.post(f"/api/sessions/{sid}/positions/{pid}/close")


def _wait_for_trades(client, sid: str, expected: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/journal/trades?session_id={sid}&limit=1")
        if response.status_code == 200 and response.json()["total"] >= expected:
            return
        time.sleep(0.1)
    raise AssertionError("timed out waiting for journal trades")


def test_journal_sessions_trades_stats_patch_export(client) -> None:
    sid = new_session(client)
    for _ in range(5):
        _make_trade(client, sid)
    _wait_for_trades(client, sid, 5)
    listener = client.app.state.journal_listeners.get(sid)
    if listener is not None:
        listener.flush()

    sessions = client.get("/api/journal/sessions").json()
    assert any(item["id"] == sid and item["trade_count"] == 5 for item in sessions)

    url = (
        f"/api/journal/trades?session_id={sid}&limit=2&offset=0"
        "&sort=exit_ts&order=desc"
    )
    page = client.get(url)
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 5
    assert len(body["items"]) == 2

    stats = client.get(f"/api/journal/stats?session_id={sid}").json()
    assert stats["trades"] == 5
    assert "profit_factor" in stats
    assert stats["long_stats"]["trades"] == 5

    equity = client.get(f"/api/journal/equity?session_id={sid}&max_points=200").json()
    assert len(equity["points"]) >= 5

    trade_id = body["items"][0]["id"]
    patched = client.patch(
        f"/api/journal/trades/{trade_id}",
        json={"notes": "note", "tags": ["t1", "tag2"]},
    )
    assert patched.status_code == 200
    assert patched.json()["notes"] == "note"
    assert patched.json()["tags"] == ["t1", "tag2"]
    fetched = client.get(f"/api/journal/trades/{trade_id}").json()
    assert fetched["notes"] == "note"

    export = client.get(f"/api/journal/export.csv?session_id={sid}")
    assert export.status_code == 200
    lines = export.text.splitlines()
    assert lines[0].startswith("id,session_id")
    assert len(lines) == 6

    too_big = client.get(f"/api/journal/trades?session_id={sid}&limit=501")
    assert too_big.status_code == 422


def test_patch_validation(client) -> None:
    sid = new_session(client)
    _make_trade(client, sid)
    _wait_for_trades(client, sid, 1)
    tid = client.get(f"/api/journal/trades?session_id={sid}&limit=1").json()["items"][0]["id"]
    assert client.patch(
        f"/api/journal/trades/{tid}", json={"notes": "x" * 2001}
    ).status_code == 422
    assert client.patch(
        f"/api/journal/trades/{tid}", json={"tags": ["x"] * 11}
    ).status_code == 422
    assert client.patch(
        f"/api/journal/trades/{tid}", json={"tags": ["x" * 25]}
    ).status_code == 422


def test_export_without_session(client) -> None:
    # endpoint should not fail when no session_id is provided
    response = client.get("/api/journal/export.csv")
    assert response.status_code == 200
    assert response.text.splitlines()[0].startswith("id,session_id")
    assert client.get("/api/journal/stats").status_code == 200
    assert client.get("/api/journal/equity?max_points=200").status_code == 200
    assert client.get("/api/journal/trades?limit=5").status_code == 200
