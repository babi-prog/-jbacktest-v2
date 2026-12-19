"""HTTP API tests: session lifecycle, candles, stepping and jumps."""

from __future__ import annotations

from api_helpers import agg, create_session, data, new_session
from factories import BASE_TS
from fastapi.testclient import TestClient


def test_health_and_symbols(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": "2.0.0"}

    symbols = client.get("/api/symbols")
    assert symbols.status_code == 200
    items = symbols.json()
    assert [item["symbol"] for item in items] == ["XAUUSD"]
    item = items[0]
    rows = data()
    assert item["timeframe_s"] == 60
    assert item["rows"] == len(rows)
    assert item["first_ts"] == rows[0][0]
    assert item["last_ts"] == rows[-1][0]
    assert item["spec"] == {
        "contract_size": 100.0,
        "tick_size": 0.01,
        "decimals": 2,
        "lot_step": 0.01,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "spread": 0.3,
        "leverage": 100.0,
    }


def test_session_state_candles_and_step(client: TestClient) -> None:
    rows = data()
    response = create_session(client)
    assert response.status_code == 201
    state = response.json()
    sid = state["session_id"]
    assert state["symbol"] == "XAUUSD"
    assert state["base_tf_s"] == 60
    assert state["view_tf_s"] == 900
    assert state["cursor_ts"] == BASE_TS
    assert state["finished"] is False
    assert state["market_session"] == "london"
    assert state["positions"] == []
    assert state["pending_orders"] == []
    assert state["account"] == {
        "balance": 10_000.0,
        "equity": 10_000.0,
        "floating_pnl": 0.0,
        "realized_pnl": 0.0,
        "used_margin": 0.0,
        "free_margin": 10_000.0,
        "margin_level": None,
    }
    assert client.get(f"/api/sessions/{sid}").json() == state

    candles = client.get(f"/api/sessions/{sid}/candles?limit=5").json()
    assert candles == {
        "candles": [{"t": BASE_TS, **agg(rows[0:1])}],
        "has_more": False,
    }



def test_step_reveals_bars_and_closes_candles(client: TestClient) -> None:
    rows = data()
    sid = new_session(client)
    step = client.post(f"/api/sessions/{sid}/step", json={"n": 1, "unit": "base"})
    assert step.status_code == 200
    body = step.json()
    assert body["cursor_ts"] == BASE_TS + 60
    assert body["advanced"] == 1
    assert body["finished"] is False
    assert body["candle"] == {"t": BASE_TS, **agg(rows[0:2])}
    assert body["new_closed"] == []
    assert body["events"] == []
    assert "truncated" in body and body["truncated"] is False

    body = client.post(f"/api/sessions/{sid}/step", json={"n": 13}).json()
    assert body["cursor_ts"] == BASE_TS + 14 * 60
    assert body["advanced"] == 13
    assert body["candle"] == {"t": BASE_TS, **agg(rows[0:15])}
    assert body["new_closed"] == []

    body = client.post(f"/api/sessions/{sid}/step", json={"n": 1}).json()
    assert body["cursor_ts"] == BASE_TS + 15 * 60
    assert body["new_closed"] == [{"t": BASE_TS, **agg(rows[0:15])}]
    assert body["candle"] == {"t": BASE_TS + 900, **agg(rows[15:16])}

    listed = client.get(f"/api/sessions/{sid}/candles?limit=500").json()
    assert listed["has_more"] is False
    assert listed["candles"] == [
        {"t": BASE_TS, **agg(rows[0:15])},
        {"t": BASE_TS + 900, **agg(rows[15:16])},
    ]
    last_only = client.get(f"/api/sessions/{sid}/candles?limit=1").json()
    assert last_only["has_more"] is True
    assert len(last_only["candles"]) == 1
    assert last_only["candles"][0]["t"] == BASE_TS + 900
    before = client.get(f"/api/sessions/{sid}/candles?before={BASE_TS + 900}&limit=5")
    assert before.json() == {
        "candles": [{"t": BASE_TS, **agg(rows[0:15])}],
        "has_more": False,
    }
    bad_limit = client.get(f"/api/sessions/{sid}/candles?limit=2001")
    assert bad_limit.status_code == 400
    assert bad_limit.json()["code"] == "invalid_limit"




def test_candles_pagination_and_view_tf_patch(client: TestClient) -> None:
    rows = data()
    sid = new_session(client, view_tf="1m")
    assert client.get(f"/api/sessions/{sid}").json()["view_tf_s"] == 60
    step = client.post(f"/api/sessions/{sid}/step", json={"n": 9, "unit": "base"}).json()
    assert step["cursor_ts"] == BASE_TS + 9 * 60
    assert len(step["new_closed"]) == 9
    assert step["candle"] == {"t": BASE_TS + 9 * 60, **agg(rows[9:10])}

    page = client.get(f"/api/sessions/{sid}/candles?limit=5").json()
    assert page["has_more"] is True
    assert [c["t"] for c in page["candles"]] == [BASE_TS + i * 60 for i in range(5, 10)]
    assert page["candles"][0] == {"t": BASE_TS + 300, **agg(rows[5:6])}
    assert page["candles"][-1] == {"t": BASE_TS + 540, **agg(rows[9:10])}
    older = client.get(
        f"/api/sessions/{sid}/candles?before={BASE_TS + 300}&limit=5"
    ).json()
    assert older["has_more"] is False
    assert [c["t"] for c in older["candles"]] == [BASE_TS + i * 60 for i in range(5)]
    assert older["candles"][0] == {"t": BASE_TS, **agg(rows[0:1])}
    assert client.get(f"/api/sessions/{sid}/candles?before={BASE_TS}").json() == {
        "candles": [],
        "has_more": False,
    }
    assert client.get(f"/api/sessions/{sid}/candles?limit=0").status_code == 400

    patched = client.patch(f"/api/sessions/{sid}", json={"view_tf": "5m"})
    assert patched.status_code == 200
    assert patched.json()["view_tf_s"] == 300
    assert patched.json()["cursor_ts"] == BASE_TS + 9 * 60
    five = client.get(f"/api/sessions/{sid}/candles?limit=500").json()
    assert five["has_more"] is False
    assert five["candles"] == [
        {"t": BASE_TS, **agg(rows[0:5])},
        {"t": BASE_TS + 300, **agg(rows[5:10])},
    ]
    bad = client.patch(f"/api/sessions/{sid}", json={"view_tf": "5s"})
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_request"
    assert client.patch("/api/sessions/missing", json={"view_tf": "5m"}).status_code == 404


def test_jump_finish_and_session_delete(client: TestClient) -> None:
    rows = data()
    sid = new_session(client)
    jumped = client.post(f"/api/sessions/{sid}/jump", json={"to_ts": BASE_TS + 30 * 60})
    assert jumped.status_code == 200
    body = jumped.json()
    assert body["cursor_ts"] == BASE_TS + 30 * 60
    assert body["advanced"] == 30
    assert body["finished"] is False
    assert body["partial"] is False
    assert body["new_closed"] == [
        {"t": BASE_TS, **agg(rows[0:15])},
        {"t": BASE_TS + 900, **agg(rows[15:30])},
    ]
    assert body["candle"] == {"t": BASE_TS + 30 * 60, **agg(rows[30:31])}

    backward = client.post(f"/api/sessions/{sid}/jump", json={"to_ts": BASE_TS})
    assert backward.status_code == 400
    assert backward.json()["code"] == "invalid_request"

    final = client.post(f"/api/sessions/{sid}/jump", json={"to_ts": BASE_TS + 10_000}).json()
    assert final["advanced"] == 89
    assert final["finished"] is True
    assert final["partial"] is False
    assert final["cursor_ts"] == BASE_TS + 119 * 60
    assert final["new_closed"] == [
        {"t": BASE_TS + 30 * 60, **agg(rows[30:45])},
        {"t": BASE_TS + 45 * 60, **agg(rows[45:60])},
        {"t": BASE_TS + 60 * 60, **agg(rows[60:75])},
        {"t": BASE_TS + 75 * 60, **agg(rows[75:90])},
        {"t": BASE_TS + 90 * 60, **agg(rows[90:105])},
    ]
    blocked = client.post(
        f"/api/sessions/{sid}/orders",
        json={"side": "long", "type": "market", "sl": 99.0, "qty": 0.1},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "session_finished"
    idle = client.post(f"/api/sessions/{sid}/step", json={"n": 1}).json()
    assert idle["advanced"] == 0 and idle["finished"] is True

    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    assert client.delete(f"/api/sessions/{sid}").status_code == 404


def test_create_validation_start_ts_and_third_session_eviction(client: TestClient) -> None:
    assert create_session(client, symbol="ZZZ").status_code == 404
    assert create_session(client, symbol="ZZZ").json()["code"] == "unknown_symbol"
    late = create_session(client, start_ts=BASE_TS + 500 * 60)
    assert late.status_code == 400
    assert late.json()["code"] == "no_data"
    assert create_session(client, view_tf="5s").status_code == 400
    assert create_session(client, start_ts="not-a-date").json()["code"] == "invalid_start_ts"

    offset = create_session(client, start_ts=BASE_TS + 30 * 60)
    assert offset.status_code == 201
    sid_offset = offset.json()["session_id"]
    assert offset.json()["cursor_ts"] == BASE_TS + 30 * 60
    only = client.get(f"/api/sessions/{sid_offset}/candles?limit=500").json()
    assert only == {
        "candles": [{"t": BASE_TS + 30 * 60, **agg(data()[30:31])}],
        "has_more": False,
    }

    naive = create_session(client, start_ts="2024-03-01T10:00:00+02:00")
    assert naive.status_code == 201
    assert naive.json()["cursor_ts"] == BASE_TS
    sid_int = create_session(client, start_ts=BASE_TS).json()["session_id"]
    assert client.get(f"/api/sessions/{sid_int}").status_code == 200

    s1 = new_session(client)
    s2 = new_session(client)
    s3 = new_session(client)
    assert client.get(f"/api/sessions/{s1}").status_code == 404
    assert client.get(f"/api/sessions/{s1}").json()["code"] == "session_not_found"
    assert client.get(f"/api/sessions/{s2}").status_code == 200
    assert client.get(f"/api/sessions/{s3}").status_code == 200
    assert len(client.app.state.registry) == 2



