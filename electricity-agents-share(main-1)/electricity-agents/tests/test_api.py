"""End-to-end FastAPI integration tests backed by `electricity_ml`."""

from __future__ import annotations


def test_health_and_readiness(client):
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "healthy"
    assert body["ml_provider"] == "electricity_ml (provided package)"
    assert body["models_all_loaded"] is True
    assert body["evidence_registry_count"] == 1150
    assert body["integrations"]["rag_enabled"] is False
    assert body["integrations"]["frontend_bundled"] is False

    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["ready"] is True


def test_forecast_and_ml_endpoints(client):
    assert client.get("/api/v1/forecast/models").json()["all_loaded"] is True
    assert client.get("/api/v1/forecast/feeders").json()["forecast_count"] == 8
    assert client.get("/api/v1/forecast/transformers").json()["forecast_count"] == 24
    assert len(client.get("/api/v1/forecast/overload-alerts").json()["alerts"]) == 24
    assert client.get("/api/v1/forecast/anomalies?limit=5").json()["returned_count"] == 5
    assert len(client.get("/api/v1/forecast/outage-risks").json()["assessments"]) == 24
    assert client.get("/api/v1/forecast/evidence/EV-TRF-KUR-F05-T03").status_code == 200
    assert client.get("/api/v1/forecast/evidence/NON-EXISTENT").status_code == 404
    assert client.post("/api/v1/forecast/demand?asset_id=KUR-F01&horizon_hours=24").status_code == 200
    assert client.post("/api/v1/forecast/overload-risk?asset_id=KUR-F04-T02").status_code == 200


def test_orchestrator_runs_approvals_and_state_endpoints(client):
    run_resp = client.post(
        "/api/v1/runs",
        json={"mode": "full_grid_cycle", "asset_id": "TX-NORTH-201", "horizon_hours": 24, "requested_by": "frontend-test"},
    )
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    run_id = run_data["run_id"]
    assert run_data["status"] == "pending_approval"
    assert run_data["pending_approvals"]

    assert client.get(f"/api/v1/runs/{run_id}").status_code == 200
    apr_id = run_data["pending_approvals"][0]["approval_id"]
    dec = client.post(
        f"/api/v1/runs/{run_id}/approvals/{apr_id}",
        json={"decision": "approved", "decided_by": "lead-operator", "notes": "Confirmed safe"},
    )
    assert dec.status_code == 200 and dec.json()["approval"]["status"] == "approved"
    assert client.post(
        f"/api/v1/runs/{run_id}/approvals/{apr_id}",
        json={"decision": "rejected", "decided_by": "lead-operator"},
    ).status_code == 409

    assert len(client.get("/api/v1/state/assets").json()) == 12
    assert client.get("/api/v1/state/assets/INVALID").status_code == 404
