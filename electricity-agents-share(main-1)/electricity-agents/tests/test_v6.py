"""Integration tests for Kurnool V6 365-day trained models & blind meter demo evaluation."""

from __future__ import annotations

from app.ml.v6_provider import (
    get_v6_models_status,
    predict_v6_feeder,
    predict_v6_transformer,
)


def test_v6_models_trained_and_beat_baselines():
    status = get_v6_models_status()
    assert status["trained"] is True
    models = status["models"]
    assert set(models.keys()) == {
        "v6_feeder_demand",
        "v6_transformer_demand",
        "v6_asset_anomaly",
        "v6_consumer_consumption",
    }
    assert models["v6_feeder_demand"]["beats_baseline_mae"] is True
    assert models["v6_transformer_demand"]["test_metrics"]["mae"] < models["v6_transformer_demand"]["baseline_7d_test_metrics"]["mae"]
    assert models["v6_transformer_demand"]["overload_classifier_test_metrics"]["roc_auc"] > 0.90
    assert models["v6_consumer_consumption"]["test_metrics"]["mae"] < models["v6_consumer_consumption"]["baseline_7d_test_metrics"]["mae"]
    assert models["v6_consumer_consumption"]["theft_allegation_blocked"] is True


def test_v6_forecasts_and_api_routes(client):
    assert client.get("/api/v1/v6/models").json()["trained"] is True

    fc = predict_v6_feeder("KUR-F01", horizon_hours=24)
    assert len(fc["hourly_points"]) == 24
    assert all(p["lower_bound_kva"] <= p["predicted_load_kva"] <= p["upper_bound_kva"] for p in fc["hourly_points"])

    tx = predict_v6_transformer("KUR-DT-01", horizon_days=7)
    assert len(tx["daily_points"]) == 7 and tx["risk_level"] in {"LOW", "MEDIUM", "HIGH"}

    assert client.post("/api/v1/v6/forecast/feeder", json={"feeder_id": "KUR-F12", "horizon_hours": 168}).status_code == 200
    assert client.post("/api/v1/v6/forecast/feeder", json={"feeder_id": "BAD"}).status_code == 404
    assert client.post("/api/v1/v6/forecast/transformer", json={"transformer_id": "KUR-DT-16", "horizon_days": 7}).status_code == 200
    assert client.post("/api/v1/v6/overload-mitigation", json={"feeder_id": "KUR-F01", "horizon_hours": 24}).status_code == 200

    # Blind evaluation on V6 held-out customer_meter_interval_demo (96 rows, zero label leakage!)
    demo = client.post("/api/v1/v6/meter-health/demo-eval")
    assert demo.status_code == 200
    body = demo.json()
    assert body["rows_evaluated_blind"] == 96
    by_id = {a["meter_id"]: a for a in body["agent_assessments"]}
    assert "MTR-000001" in by_id and "MTR-000002" in by_id
    # Both demo meters contain injected faults (stuck register / comm failure)
    assert by_id["MTR-000001"]["category"] != "NORMAL" or by_id["MTR-000002"]["category"] != "NORMAL"
