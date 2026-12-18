"""FastAPI TestClient contract tests for Fast Route endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "fastroute"
    assert body["corridor_nodes"] >= 6


def test_optimize_and_journey_evaluate_endpoints() -> None:
    payload = {
        "origin_id": "GDK",
        "destination_id": "GDM",
        "trunk_ticket_paid": 430,
        "mahalakshmi_eligible": False,
        "max_extra_budget": 250,
        "simulated_fog_level": "dense",
        "simulated_traffic_delay_min": 40,
    }
    resp = client.post("/optimize", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["routes"]) == 4
    assert data["switch_decision"]["should_switch"] is True
    assert data["switch_decision"]["recommended_stop_id"] == "ALWL"

    eval_resp = client.post("/journey/evaluate", json=payload)
    assert eval_resp.status_code == 200
    assert eval_resp.json()["weather"]["fog_risk"] == "dense_fog"


def test_ridecheap_endpoint() -> None:
    resp = client.post(
        "/ridecheap",
        json={"pickup_id": "ALWL", "destination_id": "GDM", "simulated_traffic_delay_min": 15},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["cheapest_quote"]["is_cheapest"] is True
    assert len(data["quotes"]) >= 5
