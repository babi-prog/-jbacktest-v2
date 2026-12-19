"""HTTP API tests: order preview/placement, pending orders and positions."""

from __future__ import annotations

import pytest
from api_helpers import new_session
from factories import BASE_TS
from fastapi.testclient import TestClient


def test_preview_then_place_long_with_risk_sizing(client: TestClient) -> None:
    sid = new_session(client)
    order_body = {"side": "long", "type": "market", "sl": 99.0, "risk_pct": 1.0}
    preview = client.post(f"/api/sessions/{sid}/orders/preview", json=order_body)
    assert preview.status_code == 200
    plan = preview.json()
    assert plan["valid"] is True
    assert plan["reason"] is None
    assert plan["qty"] == pytest.approx(0.76)
    assert plan["risk_amount"] == pytest.approx(98.8)
    assert plan["reward_amount"] is None
    assert plan["rr"] is None
    assert plan["margin"] == pytest.approx(0.76 * 100 * 100.3 / 100)

    placed = client.post(f"/api/sessions/{sid}/orders", json=order_body)
    assert placed.status_code == 201
    result = placed.json()
    assert result["order"] is None
    assert result["fill"]["order_id"] == 1
    assert result["fill"]["position_id"] == 1
    assert result["fill"]["price"] == pytest.approx(100.3)
    assert result["fill"]["qty"] == pytest.approx(0.76)
    assert result["fill"]["ts"] == BASE_TS
    assert result["fill"]["kind"] == "open"
    state = result["state"]
    assert len(state["positions"]) == 1
    position = state["positions"][0]
    assert position["entry_price"] == pytest.approx(100.3)
    assert position["risk_amount"] == pytest.approx(98.8)
    assert position["margin"] == pytest.approx(plan["margin"])
    assert position["sl"] == 99.0
    assert state["account"]["floating_pnl"] == pytest.approx(-22.8)
    assert state["account"]["equity"] == pytest.approx(10_000 - 22.8)
    assert state["account"]["used_margin"] == pytest.approx(plan["margin"])


def test_sl_hit_closes_position_and_lists_trade(client: TestClient) -> None:
    sid = new_session(client)
    order_body = {"side": "long", "type": "market", "sl": 99.0, "risk_pct": 1.0}
    placed = client.post(f"/api/sessions/{sid}/orders", json=order_body)
    assert placed.status_code == 201

    step = client.post(f"/api/sessions/{sid}/step", json={"n": 1, "unit": "base"})
    assert step.status_code == 200
    body = step.json()
    assert body["cursor_ts"] == BASE_TS + 60
    assert body["positions"] == []
    assert [event["type"] for event in body["events"]] == ["close"]
    payload = body["events"][0]["payload"]
    assert payload["exit_reason"] == "sl"
    assert payload["exit_price"] == pytest.approx(99.0)
    assert payload["pnl_net"] == pytest.approx(-98.8)
    account = body["account"]
    assert account["balance"] == pytest.approx(10_000 - 98.8)
    assert account["equity"] == pytest.approx(10_000 - 98.8)
    assert account["realized_pnl"] == pytest.approx(-98.8)
    assert account["used_margin"] == 0.0
    assert account["free_margin"] == pytest.approx(10_000 - 98.8)
    assert account["margin_level"] is None

    trades = client.get(f"/api/sessions/{sid}/trades?limit=100&offset=0").json()
    assert trades["total"] == 1
    assert len(trades["items"]) == 1
    trade = trades["items"][0]
    assert trade["id"] == 1
    assert trade["side"] == "long"
    assert trade["qty"] == pytest.approx(0.76)
    assert trade["entry_ts"] == BASE_TS
    assert trade["entry_price"] == pytest.approx(100.3)
    assert trade["exit_ts"] == BASE_TS + 60
    assert trade["exit_price"] == pytest.approx(99.0)
    assert trade["exit_reason"] == "sl"
    assert trade["pnl_gross"] == pytest.approx(-98.8)
    assert trade["commission"] == 0.0
    assert trade["pnl_net"] == pytest.approx(-98.8)
    assert trade["r_multiple"] == pytest.approx(-1.0)
    assert trade["risk_amount"] == pytest.approx(98.8)
    assert trade["mae"] == pytest.approx(1.8)
    assert trade["mfe"] == pytest.approx(0.0)
    assert trade["bars_held"] == 1

    account_resp = client.get(f"/api/sessions/{sid}/account").json()
    assert account_resp == account


def test_order_preview_and_place_validation_errors(client: TestClient) -> None:
    sid = new_session(client)
    cases = [
        ({"side": "long", "type": "market", "sl": 101.0, "qty": 0.1}, "invalid_sl"),
        ({"side": "long", "type": "market", "sl": 99.0, "tp": 98.0, "qty": 0.1}, "invalid_tp"),
        ({"side": "long", "type": "market", "risk_pct": 1.0}, "missing_sl"),
        ({"side": "long", "type": "market", "sl": 99.0, "qty": 0.001}, "below_min_lot"),
        ({"side": "long", "type": "market", "sl": 99.0, "qty": 100.0}, "insufficient_margin"),
        ({"side": "long", "type": "market"}, "missing_size"),
        ({"side": "long", "type": "limit", "sl": 99.0, "qty": 0.1}, "missing_price"),
    ]
    for body, reason in cases:
        preview = client.post(f"/api/sessions/{sid}/orders/preview", json=body)
        assert preview.status_code == 200, body
        plan = preview.json()
        assert plan["valid"] is False, body
        assert plan["reason"] == reason, body
        expected_qty = 100.0 if reason == "insufficient_margin" else 0.0
        assert plan["qty"] == expected_qty, body
        placed = client.post(f"/api/sessions/{sid}/orders", json=body)
        assert placed.status_code == 400, body
        assert placed.json() == {"detail": reason, "code": reason}
    odd = client.post(f"/api/sessions/{sid}/orders/preview", json={"side": "up", "type": "market"})
    assert odd.status_code == 422
    assert odd.json()["code"] == "validation_error"
    assert isinstance(odd.json()["detail"], str)
    missing = client.get("/api/sessions/nope")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "session not found: nope", "code": "session_not_found"}
    assert client.get("/api/nope").status_code == 404


def test_pending_order_lifecycle(client: TestClient) -> None:
    sid = new_session(client)
    body = {"side": "long", "type": "limit", "entry_price": 90.0, "sl": 85.0, "qty": 1.0}
    placed = client.post(f"/api/sessions/{sid}/orders", json=body)
    assert placed.status_code == 201
    result = placed.json()
    assert result["fill"] is None
    order = result["order"]
    assert order["id"] == 1
    assert order["type"] == "limit"
    assert order["price"] == 90.0
    assert order["qty"] == 1.0
    assert order["sl"] == 85.0
    assert order["placed_ts"] == BASE_TS
    assert len(result["state"]["pending_orders"]) == 1

    patched = client.patch(f"/api/sessions/{sid}/orders/1", json={"price": 90.5, "sl": 85.5})
    assert patched.status_code == 200
    assert patched.json()["order"]["price"] == 90.5
    assert patched.json()["order"]["sl"] == 85.5
    assert patched.json()["state"]["pending_orders"][0]["price"] == 90.5

    bad = client.patch(f"/api/sessions/{sid}/orders/1", json={"sl": 95.0})
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_sl"
    missing = client.patch(f"/api/sessions/{sid}/orders/99", json={"price": 91.0})
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"

    deleted = client.delete(f"/api/sessions/{sid}/orders/1")
    assert deleted.status_code == 200
    assert deleted.json()["state"]["pending_orders"] == []
    again = client.delete(f"/api/sessions/{sid}/orders/1")
    assert again.status_code == 404
    assert again.json()["code"] == "not_found"


def test_position_patch_close_and_manual_trade(client: TestClient) -> None:
    sid = new_session(client)
    body = {"side": "long", "type": "market", "sl": 95.0, "tp": 110.0, "qty": 1.0}
    placed = client.post(f"/api/sessions/{sid}/orders", json=body)
    assert placed.status_code == 201
    pid = placed.json()["fill"]["position_id"]
    assert pid == 1

    patched = client.patch(
        f"/api/sessions/{sid}/positions/{pid}", json={"sl": 96.0, "tp": 105.0}
    )
    assert patched.status_code == 200
    assert patched.json()["position"]["sl"] == 96.0
    assert patched.json()["position"]["tp"] == 105.0
    assert patched.json()["state"]["positions"][0]["sl"] == 96.0
    assert client.patch(f"/api/sessions/{sid}/positions/{pid}", json={"sl": 101.0}).json() == {
        "detail": "invalid_sl",
        "code": "invalid_sl",
    }
    assert client.patch(f"/api/sessions/{sid}/positions/{pid}", json={"tp": 99.0}).json() == {
        "detail": "invalid_tp",
        "code": "invalid_tp",
    }
    missing = client.patch(f"/api/sessions/{sid}/positions/99", json={"sl": 90.0})
    assert missing.status_code == 404

    closed = client.post(f"/api/sessions/{sid}/positions/{pid}/close")
    assert closed.status_code == 200
    result = closed.json()
    trade = result["trade"]
    assert trade["exit_reason"] == "manual"
    assert trade["exit_price"] == pytest.approx(100.0)
    assert trade["pnl_gross"] == pytest.approx((100.0 - 100.3) * 100.0)
    assert trade["pnl_net"] == pytest.approx(-30.0)
    assert trade["exit_ts"] == BASE_TS
    assert result["state"]["positions"] == []
    assert result["state"]["account"]["balance"] == pytest.approx(9_970.0)
    assert client.post(f"/api/sessions/{sid}/positions/{pid}/close").status_code == 404



