"""Registry eviction unit test and WebSocket autoplay tests."""

from __future__ import annotations

import time

import pytest
from api_helpers import new_session
from factories import BASE_TS
from fastapi.testclient import TestClient

from backend.engine.registry import SessionRegistry


def test_registry_lru_ttl_and_unit_eviction() -> None:
    now = {"t": 1000.0}
    registry = SessionRegistry(max_sessions=2, ttl_s=10.0, clock=lambda: now["t"])
    a, b, c = object(), object(), object()
    id_a = registry.create(a)  # type: ignore[arg-type]
    now["t"] = 1001.0
    id_b = registry.create(b)  # type: ignore[arg-type]
    now["t"] = 1002.0
    assert registry.get(id_a) is a  # touch a so b becomes least recently used
    now["t"] = 1003.0
    id_c = registry.create(c)  # type: ignore[arg-type]
    assert len(registry) == 2
    with pytest.raises(KeyError):
        registry.get(id_b)
    assert registry.get(id_a) is a and registry.get(id_c) is c

    now["t"] = 1013.0  # a idle exactly 10s: still live (expiry is strictly greater)
    assert registry.get(id_a) is a
    now["t"] = 1024.0  # a idle 11s, c idle 21s: both expire
    assert registry.purge() == 2
    assert len(registry) == 0
    with pytest.raises(KeyError):
        registry.get(id_c)


def test_websocket_play_pause_speed_and_finish(client: TestClient) -> None:
    def wait_for(ws, wanted: str, limit: int = 80) -> dict:
        for _ in range(limit):
            message = ws.receive_json()
            if message["type"] == wanted:
                return message
        raise AssertionError(f"never received {wanted}")

    sid = new_session(client)
    with client.websocket_connect(f"/ws/sessions/{sid}") as ws:
        ws.send_json({"action": "dance"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"action": "play", "bars_per_sec": 60, "unit": "base"})
        started = time.monotonic()
        seen = 0
        last_ts = BASE_TS
        while seen < 6:
            message = ws.receive_json()
            assert message["type"] == "step"
            assert message["advanced"] >= 1
            assert message["cursor_ts"] > last_ts
            last_ts = message["cursor_ts"]
            seen += 1
        elapsed = time.monotonic() - started
        assert elapsed >= 5 * (1.0 / 30.0) * 0.8  # frames capped at 30/s
        ws.send_json({"action": "set_speed", "bars_per_sec": 300})
        ws.send_json({"action": "pause"})
        wait_for(ws, "paused")
        ws.send_json({"action": "play", "bars_per_sec": 300, "unit": "base"})
        wait_for(ws, "step")
        ws.send_json({"action": "pause"})
        wait_for(ws, "paused")
        ws.send_json({"action": "play", "bars_per_sec": 0})
        error = wait_for(ws, "error")
        assert error["detail"] == "bars_per_sec must be positive"
        ws.send_json({"action": "play", "bars_per_sec": 100, "unit": "bogus"})
        assert wait_for(ws, "error")["type"] == "error"

    last_sid = new_session(client, start_ts=BASE_TS + 119 * 60)
    with client.websocket_connect(f"/ws/sessions/{last_sid}") as ws:
        ws.send_json({"action": "play", "bars_per_sec": 300, "unit": "base"})
        kinds = []
        for _ in range(5):
            message = ws.receive_json()
            kinds.append(message["type"])
            if message["type"] == "finished":
                break
        assert kinds[-1] == "finished"
        assert kinds.count("step") >= 1

