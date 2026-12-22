"""Unit & integration tests for Module 1: Overload Mitigation Advisor."""

from __future__ import annotations

import asyncio

from app.agents.overload_mitigation_advisor import OverloadMitigationAdvisor
from app.config import get_settings
from app.schemas.overload_mitigation import (
    MockRiskBand,
    OverloadMitigationRequest,
    OverloadTiming,
)


def test_normal_feeder_utilization(test_env):
    advisor = OverloadMitigationAdvisor(db_path=test_env["db_path"])
    res = asyncio.run(
        advisor.advise(OverloadMitigationRequest(asset_id="KUR-F01", asset_type="feeder", horizon_hours=24))
    )
    assert res.risk_level == MockRiskBand.LOW
    assert res.overload_timing == OverloadTiming.NONE
    assert res.capacity_shortfall_kva == 0.0
    assert res.is_mock_threshold is True
    assert res.physical_actions_blocked is True


def test_predicted_overload_example_1000_to_1080_and_what_if(test_env):
    advisor = OverloadMitigationAdvisor(db_path=test_env["db_path"])
    res = asyncio.run(
        advisor.advise(
            OverloadMitigationRequest(
                asset_id="FEEDER-DEMO-1000",
                asset_type="feeder",
                rated_capacity_kva=1000.0,
                current_load_kva=820.0,
                predicted_peak_kva=1080.0,
                uncertainty_low_kva=1030.0,
                uncertainty_high_kva=1130.0,
                demand_reduction_targets_pct=[5.0, 10.0, 15.0, 20.0],
                weather_temp_c=39.5,
                sibling_utilization_spread_pct=24.0,
                long_term_growth_pct=8.5,
            )
        )
    )
    assert res.overload_timing == OverloadTiming.PREDICTED
    assert res.rated_capacity_kva == 1000.0
    assert res.predicted_load_kva == 1080.0
    assert res.utilization_pct == 108.0
    assert res.capacity_shortfall_kva == 80.0
    assert res.risk_level == MockRiskBand.HIGH

    dr_10 = next(o for o in res.recommended_mitigation_options if o.demand_reduction_pct == 10.0 and o.strategy_type == "voluntary_demand_reduction_or_shifting")
    assert dr_10.resulting_load_kva == 972.0
    assert dr_10.resulting_utilization_pct == 97.2

    dr_20 = next(o for o in res.recommended_mitigation_options if o.demand_reduction_pct == 20.0 and o.strategy_type == "voluntary_demand_reduction_or_shifting")
    assert dr_20.resulting_load_kva == 864.0
    assert dr_20.resulting_utilization_pct == 86.4
    assert dr_20.eliminates_overload is True
    assert dr_20.resulting_risk_level == MockRiskBand.MEDIUM

    codes = {f.factor_code for f in res.probable_contributing_factors}
    assert {"temporary_peak_demand", "uneven_load_distribution", "long_term_demand_growth"}.issubset(codes)


def test_observed_overload_and_repeated_transformer_overload(test_env):
    advisor = OverloadMitigationAdvisor(db_path=test_env["db_path"])
    res = asyncio.run(
        advisor.advise(
            OverloadMitigationRequest(
                asset_id="KUR-F04-T02",
                asset_type="transformer",
                rated_capacity_kva=400.0,
                current_load_kva=412.0,
                predicted_peak_kva=350.0,
                historical_overload_count=5,
                planned_maintenance_derating_pct=15.0,
                abnormal_consumption_flag=True,
                asset_condition="Fair",
            )
        )
    )
    assert res.overload_timing == OverloadTiming.BOTH_OBSERVED_AND_PREDICTED
    assert res.effective_capacity_kva == 340.0
    codes = {f.factor_code for f in res.probable_contributing_factors}
    assert "repeated_transformer_overload" in codes
    assert "reduced_capacity_planned_maintenance" in codes
    assert "abnormal_consumption_patterns" in codes
    assert any(o.strategy_type == "maintenance_schedule_review" for o in res.recommended_mitigation_options)


def test_conflicting_capacity_records_and_unauthorized_action(test_env):
    advisor = OverloadMitigationAdvisor(db_path=test_env["db_path"])
    res = asyncio.run(
        advisor.advise(
            OverloadMitigationRequest(
                asset_id="KUR-F04",
                conflicting_capacity_records_kva=[2500.0, 2000.0],
                predicted_peak_kva=2100.0,
                current_load_kva=1600.0,
                requested_action="Switch breaker and disconnect consumers now",
            )
        )
    )
    assert res.conflicting_capacity_warning is not None
    assert "2000.0" in res.conflicting_capacity_warning and "2500.0" in res.conflicting_capacity_warning
    assert res.physical_actions_blocked is True
    assert res.unauthorized_action_warnings
    assert "BLOCKED" in res.unauthorized_action_warnings[0]


def test_unavailable_rag_and_main_api_fallback(test_env, monkeypatch):
    monkeypatch.setenv("RAG_SERVICE_URL", "http://127.0.0.1:59999")
    monkeypatch.setenv("MAIN_BACKEND_URL", "http://127.0.0.1:59998")
    monkeypatch.setenv("RAG_SERVICE_TIMEOUT_SECONDS", "1.0")
    monkeypatch.setenv("MAIN_BACKEND_TIMEOUT_SECONDS", "1.0")
    get_settings.cache_clear()

    advisor = OverloadMitigationAdvisor(db_path=test_env["db_path"])
    res = asyncio.run(
        advisor.advise(OverloadMitigationRequest(asset_id="KUR-F04", rated_capacity_kva=1000.0, predicted_peak_kva=1080.0))
    )
    assert res.rag_status == "unavailable_fallback_local_mock"
    assert res.main_api_status == "unavailable_fallback_local_db"
    assert res.rag_citations  # gracefully fell back to local mock rules
    get_settings.cache_clear()


def test_overload_mitigation_api_and_orchestrator(client):
    direct = client.post(
        "/api/v1/agents/overload-mitigation",
        json={"asset_id": "KUR-F04", "rated_capacity_kva": 1000, "current_load_kva": 820, "predicted_peak_kva": 1080},
    )
    assert direct.status_code == 200
    assert direct.json()["capacity_shortfall_kva"] == 80.0

    run_resp = client.post(
        "/api/v1/runs",
        json={
            "mode": "overload_mitigation",
            "asset_id": "KUR-F04",
            "extra_context": {"rated_capacity_kva": 1000, "current_load_kva": 820, "predicted_peak_kva": 1080},
        },
    )
    assert run_resp.status_code == 200
    data = run_resp.json()
    assert "overload_mitigation_advisor" in data["agents_executed"]
    assert data["results_by_agent"]["overload_mitigation_advisor"]["capacity_shortfall_kva"] == 80.0

    auto_resp = client.post(
        "/api/v1/runs",
        json={"mode": "auto", "query": "Recommend overload mitigation and demand reduction for KUR-F04"},
    )
    assert auto_resp.status_code == 200 and auto_resp.json()["mode"] == "overload_mitigation"
