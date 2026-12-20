"""Integration tests for the FastAPI web demo and automated simulator."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.simulator import run_live_rollback_demo, run_security_scenarios
from src.web.app import create_app


def test_web_ui_served_and_state_endpoint() -> None:
    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Simulasi Meteran Listrik Prabayar" in resp.text

    state = client.get("/api/state").json()
    assert state["device_id"] == "METER-001"
    assert state["basic"]["state"]["balance"] == 0
    assert state["protected"]["state"]["balance"] == 0

    # Verify saved benchmark endpoint
    latest = client.get("/api/experiments/latest")
    assert latest.status_code == 200
    assert "available" in latest.json()


def test_web_single_meter_keypad_redeem() -> None:
    client = TestClient(create_app())
    issued = client.post("/api/tokens/issue", json={"credit": 75, "device_id": "METER-001"}).json()
    meter_code = issued["issued"]["meter_code"]
    assert len(meter_code.replace("-", "")) == 20

    r_basic = client.post(
        "/api/tokens/redeem-one",
        json={"target": "basic", "meter_code": meter_code},
    ).json()
    assert r_basic["result"]["accepted"] is True
    assert r_basic["state"]["basic"]["state"]["balance"] == 75
    assert r_basic["state"]["protected"]["state"]["balance"] == 0

    r_prot = client.post(
        "/api/tokens/redeem-one",
        json={"target": "protected", "meter_code": meter_code},
    ).json()
    assert r_prot["result"]["accepted"] is True
    assert r_prot["state"]["protected"]["state"]["balance"] == 75

    # Single-meter rollback simulation: Basic accepts replay, Protected blocks it
    rb_basic = client.post("/api/meter/rollback", json={"target": "basic"}).json()
    assert rb_basic["from_version"] == 1 and rb_basic["to_version"] == 0
    assert rb_basic["replay_meter_code"] == meter_code
    replay_basic = client.post(
        "/api/tokens/redeem-one",
        json={"target": "basic", "meter_code": rb_basic["replay_meter_code"]},
    ).json()
    assert replay_basic["result"]["accepted"] is True
    assert replay_basic["state"]["basic"]["total_dispensed_credit"] == 150

    rb_prot = client.post("/api/meter/rollback", json={"target": "protected"}).json()
    assert rb_prot["from_version"] == 1 and rb_prot["to_version"] == 0
    replay_prot = client.post(
        "/api/tokens/redeem-one",
        json={"target": "protected", "meter_code": rb_prot["replay_meter_code"]},
    ).json()
    assert replay_prot["result"]["accepted"] is False
    assert replay_prot["result"]["status"] == "ROLLBACK_DETECTED"
    assert replay_prot["state"]["protected"]["total_dispensed_credit"] == 75


def test_web_guided_rollback_demo_endpoint() -> None:
    client = TestClient(create_app())
    resp = client.post("/api/demo/guided-rollback")
    assert resp.status_code == 200
    data = resp.json()
    summary = data["summary"]
    assert summary["basic_replay_accepted"] is True
    assert summary["basic_total_dispensed"] == 350
    assert summary["protected_replay_accepted"] is False
    assert summary["protected_status"] == "ROLLBACK_DETECTED"
    assert summary["protected_total_dispensed"] == 225


def test_web_manual_issue_snapshot_rollback_and_attacks() -> None:
    client = TestClient(create_app())

    # Issue and redeem
    issued = client.post("/api/tokens/issue", json={"credit": 80, "device_id": "METER-001"}).json()
    tok = issued["issued"]["token"]
    redeem = client.post("/api/tokens/redeem", json={"token": tok}).json()
    assert redeem["basic"]["accepted"] is True
    assert redeem["protected"]["accepted"] is True

    # Tamper ciphertext
    tamper = client.post(
        "/api/tokens/tamper-and-redeem",
        json={"token": tok, "target": "ciphertext"},
    ).json()
    assert tamper["basic"]["status"] == "HMAC_INVALID"
    assert tamper["protected"]["status"] == "HMAC_INVALID"

    # Wrong key and wrong device
    wk = client.post("/api/demo/wrong-key").json()
    assert wk["basic"]["status"] == "HMAC_INVALID"
    assert wk["protected"]["status"] == "HMAC_INVALID"

    wd = client.post("/api/demo/wrong-device").json()
    assert wd["basic"]["status"] == "WRONG_DEVICE"
    assert wd["protected"]["status"] == "WRONG_DEVICE"

    # Mid-commit crash recovery
    crash = client.post("/api/demo/mid-commit-crash").json()
    assert crash["crash_simulated"] is True
    assert crash["interrupted_token_replay"]["recovered_from_crash"] is True
    assert crash["interrupted_token_replay"]["status"] == "REPLAY_DETECTED"
    assert crash["protected"]["accepted"] is True

    # Local state tampering
    st = client.post("/api/demo/state-tamper").json()
    assert st["protected"]["status"] == "STATE_TAMPERED"

    # Reset works cleanly
    reset_state = client.post("/api/reset").json()
    assert reset_state["basic"]["state"]["version"] == 0
    assert reset_state["protected"]["trusted_counter"]["version"] == 0


def test_simulator_live_demo_and_scenarios() -> None:
    demo = run_live_rollback_demo()
    assert demo["summary"]["basic_replayed_accepted"] is True
    assert demo["summary"]["protected_replayed_accepted"] is False
    assert demo["summary"]["protected_status"] == "ROLLBACK_DETECTED"

    scenarios = run_security_scenarios(trials=5, crash_trials=3)
    for key, item in scenarios.items():
        assert item["passed"] is True, f"Scenario {key} failed: {item}"
