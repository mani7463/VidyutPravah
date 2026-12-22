from app.main import app


def test_health_endpoint_returns_ok_and_request_id(client):
    resp = client.get("/health", headers={"X-Request-ID": "req-test-123"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "req-test-123"
    body = resp.json()
    assert body["service"] == "electricity-main"
    assert body["use_mock_services"] is True
    assert body["downstream_config"]["agent_api_url"] == "mock_fixture"


def test_openapi_exposes_expected_public_and_internal_routes():
    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/health",
        "/api/v1/dashboard",
        "/api/v1/consumers",
        "/api/v1/complaints",
        "/api/v1/complaints/analyze",
        "/api/v1/outages",
        "/api/v1/outages/{event_id}/approve-restoration",
        "/api/v1/assets",
        "/api/v1/assets/{asset_id}",
        "/api/v1/forecasts",
        "/api/v1/forecasts/what-if",
        "/api/v1/assistant/ask",
        "/api/v1/assistant/rag-retrieve",
        "/api/v1/assistant/approvals",
        "/internal/v1/assets",
        "/internal/v1/assets/{asset_id}",
        "/internal/v1/telemetry",
        "/internal/v1/complaints",
        "/internal/v1/outages",
        "/internal/v1/staff",
        "/internal/v1/evidence",
    }
    missing = expected - paths
    assert not missing, f"Missing expected API routes: {sorted(missing)}"


def test_mock_assistant_ask_follows_agent_contract(client):
    resp = client.post(
        "/api/v1/assistant/ask",
        json={
            "query": "Low voltage near market",
            "task": "complaint_analysis",
            "asset_id": "F01",
            "locale": "en",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "needs_review"
    assert data["requires_review"] is True
    assert data["service_mode"] == "mock"
    assert isinstance(data["evidence"], list)
    assert isinstance(data["citations"], list)
    assert isinstance(data["warnings"], list)


def test_mock_forecast_and_what_if_scaling(client):
    base = client.post(
        "/api/v1/forecasts",
        json={"asset_id": "F01", "horizon": "24h"},
    )
    assert base.status_code == 200
    base_data = base.json()
    assert base_data["risk_threshold_source"] == "synthetic_seed_mock_config_70_90"
    assert base_data["is_prediction"] is True

    what_if = client.post(
        "/api/v1/forecasts/what-if",
        json={"asset_id": "F01", "horizon": "24h", "demand_multiplier": 1.3},
    )
    assert what_if.status_code == 200
    wf_data = what_if.json()
    assert wf_data["predicted_peak_kva"] > base_data["predicted_peak_kva"]
    assert wf_data["requires_review"] is True


def test_rag_retrieve_mock_approved_and_no_evidence(client):
    ok = client.post(
        "/api/v1/assistant/rag-retrieve",
        json={"query": "operating limits escalation rules", "approved_only": True},
    )
    assert ok.status_code == 200
    assert ok.json()["evidence_found"] is True

    empty = client.post(
        "/api/v1/assistant/rag-retrieve",
        json={"query": "unverified rumor policy", "approved_only": True},
    )
    assert empty.status_code == 200
    assert empty.json()["evidence_found"] is False
    assert empty.json()["passages"] == []
