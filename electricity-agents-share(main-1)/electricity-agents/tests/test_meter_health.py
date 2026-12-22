"""Unit & integration tests for Module 2: Smart Meter Health Monitoring Agent."""

from __future__ import annotations

import asyncio

from app.agents.meter_health_agent import MeterHealthAgent
from app.schemas.meter_health import MeterAssessmentCategory, MeterHealthRequest
from app.tools.meter_tools import generate_smart_meter_fixture


def test_smart_meter_all_fault_categories_and_fixture(test_env):
    path = generate_smart_meter_fixture()
    assert path.exists()

    agent = MeterHealthAgent(db_path=test_env["db_path"])
    res = asyncio.run(agent.analyze(MeterHealthRequest()))

    by_id = {a.meter_id: a for a in res.assessments}
    assert res.analyzed_meter_count == 14

    # Normal meters (including register reset handled without false fault alarm!)
    assert by_id["MTR-NORM-01"].assessment_category == MeterAssessmentCategory.NORMAL
    assert by_id["MTR-NORM-02"].assessment_category == MeterAssessmentCategory.NORMAL
    assert by_id["MTR-RESET-01"].assessment_category == MeterAssessmentCategory.NORMAL

    # Usage anomalies (sudden spike & persistent zero — NO theft accusation!)
    assert by_id["MTR-SPIKE-01"].assessment_category == MeterAssessmentCategory.USAGE_ANOMALY
    assert by_id["MTR-ZERO-01"].assessment_category == MeterAssessmentCategory.USAGE_ANOMALY
    assert by_id["MTR-ZERO-01"].theft_allegation_blocked is True

    # Hardware/register/physics fault suspicions
    assert by_id["MTR-STUCK-01"].assessment_category == MeterAssessmentCategory.METER_FAULT_SUSPECTED
    assert by_id["MTR-INCON-01"].assessment_category == MeterAssessmentCategory.METER_FAULT_SUSPECTED
    assert by_id["MTR-ERR-01"].assessment_category == MeterAssessmentCategory.METER_FAULT_SUSPECTED
    assert by_id["MTR-STUCK-01"].human_verification_required is True

    # Communication failure & missing telemetry
    assert by_id["MTR-COMM-01"].assessment_category == MeterAssessmentCategory.COMMUNICATION_FAILURE_SUSPECTED
    assert by_id["MTR-MISS-01"].assessment_category == MeterAssessmentCategory.DATA_QUALITY_ISSUE

    # Simultaneous neighbourhood outage across 3 meters on KUR-F02-T01
    for mid in ("MTR-OUT-01", "MTR-OUT-02", "MTR-OUT-03"):
        assert by_id[mid].assessment_category == MeterAssessmentCategory.NETWORK_OUTAGE_SUSPECTED
    assert any(c["transformer_id"] == "KUR-F02-T01" for c in res.network_outage_clusters)

    # Insufficient evidence
    assert by_id["MTR-INSUF-01"].assessment_category == MeterAssessmentCategory.INSUFFICIENT_EVIDENCE

    # Chronological ML metrics present
    fc_m = res.model_metrics["consumption_forecast"]
    assert fc_m["split_method"] == "chronological_80_20"
    assert fc_m["training_samples"] > 0 and "mae_kwh" in fc_m


def test_meter_health_api_and_orchestrator(client):
    direct = client.post("/api/v1/agents/meter-health", json={"meter_id": "MTR-STUCK-01"})
    assert direct.status_code == 200
    body = direct.json()
    assert body["analyzed_meter_count"] == 1
    assert body["assessments"][0]["assessment_category"] == "METER_FAULT_SUSPECTED"

    run_resp = client.post(
        "/api/v1/runs",
        json={"mode": "meter_health_analysis", "extra_context": {"transformer_id": "KUR-F02-T01"}},
    )
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert "meter_health_agent" in data["agents_executed"]
    assert "complaint_agent" in data["agents_executed"]
    assert "outage_agent" in data["agents_executed"]

    auto_resp = client.post(
        "/api/v1/runs",
        json={"mode": "auto", "query": "Run smart meter health check for stuck register"},
    )
    assert auto_resp.status_code == 200 and auto_resp.json()["mode"] == "meter_health_analysis"
