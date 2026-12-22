"""Tests verifying integration with the untouched `electricity_ml` package (Models 1–5)."""

from __future__ import annotations

from app.ml.provider import (
    build_feeder_horizon_forecast,
    detect_consumer_meter_anomalies,
    get_official_model_statuses,
    get_transformer_forecast_view,
)
from electricity_ml.agent_tools import (
    get_anomalies,
    get_evidence,
    get_feeder_forecast,
    get_model_performance,
    get_outage_risks,
    get_overload_alerts,
    get_transformer_forecast,
)


def test_official_electricity_ml_models_loaded():
    status = get_official_model_statuses()
    assert status["all_loaded"] is True
    assert status["evidence_registry_count"] == 1150
    names = {m["model_name"] for m in status["models"]}
    assert names == {
        "model_1_feeder_demand_forecasting",
        "model_2_transformer_demand_forecasting",
        "model_3_overload_intelligence",
        "model_4_anomaly_detection",
        "model_5_outage_risk_intelligence",
    }


def test_agent_tools_direct_outputs():
    assert get_feeder_forecast()["forecast_count"] == 8
    assert get_transformer_forecast()["forecast_count"] == 24
    assert len(get_overload_alerts()["alerts"]) == 24
    assert get_anomalies(limit=5)["returned_count"] == 5
    assert len(get_outage_risks()["assessments"]) == 24
    ev = get_evidence("EV-TRF-KUR-F05-T03")
    assert ev["evidence"]["source_table"] == "Transformers.csv"
    assert get_model_performance()["models"]["model_1_feeder_demand_forecasting"]["metrics"]["comparison_vs_baseline"]["beats_baseline_on_rmse"] is True


def test_feeder_horizon_and_missing_history_guard(test_env):
    from app.database.kurnool_repository import NetworkRiskRepository

    net = NetworkRiskRepository(db_path=test_env["db_path"])
    meta = net.get_feeder("KUR-F01") or {}
    hist = net.get_feeder_hourly("KUR-F01", limit=240)

    fc24 = build_feeder_horizon_forecast("KUR-F01", meta, hist, horizon_hours=24)
    assert fc24["status"] == "ok" and len(fc24["hourly_points"]) == 24
    assert fc24["verification_status"] == "MODEL INFERENCE"

    fc30 = build_feeder_horizon_forecast("KUR-F01", meta, hist, horizon_hours=720)
    assert len(fc30["daily_summary"]) >= 30

    miss = build_feeder_horizon_forecast("KUR-MISSING", meta, hist[:5], horizon_hours=24)
    assert miss["status"] == "insufficient_data" and not miss["hourly_points"]


def test_transformer_view_and_meter_no_theft_guard():
    view = get_transformer_forecast_view("KUR-F04-T02")
    assert view["risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert view["qualitative_outage_risk_model5"]["risk_level"] == "HIGH"
    assert "supporting_evidence_ids" in view

    rows = [
        {
            "reading_date": f"2026-12-{d:02d}",
            "meter_no": "KUR-MTR-000001",
            "customer_id": "CUST-0001",
            "transformer_no": "KUR-F01-T01",
            "feeder_no": "KUR-F01",
            "daily_energy_kwh": 9.0,
        }
        for d in range(1, 20)
    ] + [
        {
            "reading_date": "2026-12-22",
            "meter_no": "KUR-MTR-000001",
            "customer_id": "CUST-0001",
            "transformer_no": "KUR-F01-T01",
            "feeder_no": "KUR-F01",
            "daily_energy_kwh": 60.0,
        }
    ]
    res = detect_consumer_meter_anomalies(rows)
    assert res["anomaly_count"] >= 1
    assert res["theft_allegation_blocked"] is True
