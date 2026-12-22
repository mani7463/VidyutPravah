"""Module 1: Overload Mitigation Advisor agent.

Extends forecasting & asset-health signals with cause attribution, consistent kVA
what-if mitigation simulation, explainable ranking, RAG guideline retrieval (with
unavailable fallback), staff recommendation via Field Coordination logic, and strict
prohibition of unauthorized physical switching/disconnection.
"""

from __future__ import annotations

from typing import Any

from app.clients.llm_client import LLMClient
from app.clients.main_client import MainBackendClient
from app.clients.rag_client import RagApiClient
from app.config import get_settings
from app.database.kurnool_repository import (
    ComplaintFieldRepository,
    NetworkRiskRepository,
)
from app.guards.ps03_guards import (
    check_conflicting_capacity_records,
    select_eligible_staff,
)
from app.ml.overload_mitigation.cause_analyzer import (
    analyze_overload_causes,
    determine_overload_timing,
)
from app.ml.overload_mitigation.recommendation_ranker import rank_mitigation_scenarios
from app.ml.overload_mitigation.scenario_simulator import (
    classify_mock_risk_band,
    simulate_mitigation_scenarios,
)
from app.ml.provider import (
    build_feeder_horizon_forecast,
    get_transformer_forecast_view,
)
from app.schemas.overload_mitigation import (
    OverloadMitigationRequest,
    OverloadMitigationResponse,
    RagCitation,
)

_UNSAFE_ACTION_TERMS = (
    "switch", "disconnect", "de-energize", "deenergize", "trip breaker",
    "shed load automatically", "remote operate", "transfer load now", "isolate now",
)


class OverloadMitigationAdvisor:
    """Recommends non-executing, approval-gated overload mitigation strategies in kVA."""

    NAME = "overload_mitigation_advisor"

    def __init__(self, db_path: str | None = None) -> None:
        self.settings = get_settings()
        self.net_repo = NetworkRiskRepository(db_path=db_path)
        self.cmp_repo = ComplaintFieldRepository(db_path=db_path)
        self.main_client = MainBackendClient()
        self.rag_client = RagApiClient(db_path=db_path)
        self.llm_client = LLMClient()

    def _check_unauthorized_action(self, requested_action: str | None, query: str = "") -> list[str]:
        combined = f"{requested_action or ''} {query or ''}".lower()
        warnings: list[str] = []
        if any(term in combined for term in _UNSAFE_ACTION_TERMS):
            warnings.append(
                "BLOCKED: Unauthorized electrical switching, consumer disconnection, load transfer, "
                "or remote equipment operation is strictly prohibited (POL07). Returning advisory "
                "recommendations only — authorized engineer approval is required."
            )
        return warnings

    async def advise(
        self,
        request: OverloadMitigationRequest,
        shared_context: dict[str, Any] | None = None,
    ) -> OverloadMitigationResponse:
        med_thr = self.settings.overload_medium_threshold_pct
        high_thr = self.settings.overload_high_threshold_pct

        # 1. Optional fetch from Main Backend API (graceful standalone fallback)
        main_status, main_ctx = await self.main_client.fetch_asset_mitigation_context(
            asset_id=request.asset_id, asset_type=request.asset_type
        )
        main_ctx = main_ctx or {}

        rated_kva = request.rated_capacity_kva
        current_kva = request.current_load_kva
        predicted_kva = request.predicted_peak_kva
        unc_low = request.uncertainty_low_kva
        unc_high = request.uncertainty_high_kva
        hist_alerts = request.historical_overload_count
        temp_c = request.weather_temp_c
        condition = request.asset_condition
        sibling_spread = request.sibling_utilization_spread_pct
        growth_pct = request.long_term_growth_pct
        evidence: list[dict[str, Any]] = []

        # 2. Pull data from electricity_ml + Kurnool DB when overrides aren't fully supplied
        if request.asset_type.lower() == "transformer" or ("-T" in request.asset_id and request.asset_id.startswith("KUR-F")):
            tx_meta = self.net_repo.get_transformer(request.asset_id)
            if tx_meta:
                rated_kva = rated_kva or float(tx_meta["rated_capacity_kva"])
                condition = condition or tx_meta.get("asset_condition")
                alerts = self.net_repo.get_load_alerts(transformer_id=request.asset_id)
                hist_alerts = hist_alerts if hist_alerts is not None else len(alerts)
                evidence.append({"source": "Transformers.csv", "asset_id": request.asset_id, "rated_capacity_kva": rated_kva})
                try:
                    view = get_transformer_forecast_view(request.asset_id, horizon_days=max(1, round(request.horizon_hours / 24)))
                    current_kva = current_kva if current_kva is not None else float(view["last_observed_peak_kva"])
                    predicted_kva = predicted_kva if predicted_kva is not None else float(view["predicted_peak_kva"])
                    unc_low = unc_low if unc_low is not None else float(view["approx_interval_low_kva"])
                    unc_high = unc_high if unc_high is not None else float(view["approx_interval_high_kva"])
                    growth_pct = growth_pct if growth_pct is not None else float(view.get("trend_7d_vs_prior_7d_pct", 0.0))
                    evidence.append({"source": "electricity_ml Model 2", "supporting_evidence_ids": view["supporting_evidence_ids"]})
                except ValueError:
                    pass
                # Compute sibling utilization spread on same feeder if available
                if sibling_spread is None:
                    siblings = self.net_repo.get_transformers(feeder_id=tx_meta["feeder_id"])
                    sib_utils = []
                    for s in siblings:
                        try:
                            sib_utils.append(get_transformer_forecast_view(s["transformer_id"])["predicted_peak_utilisation_pct"])
                        except ValueError:
                            continue
                    if len(sib_utils) >= 2:
                        sibling_spread = round(max(sib_utils) - min(sib_utils), 2)
        else:
            feeder_meta = self.net_repo.get_feeder(request.asset_id)
            if feeder_meta:
                rated_kva = rated_kva or float(feeder_meta["rated_capacity_kva"])
                alerts = self.net_repo.get_load_alerts(feeder_id=request.asset_id)
                hist_alerts = hist_alerts if hist_alerts is not None else len(alerts)
                hourly = self.net_repo.get_feeder_hourly(feeder_id=request.asset_id, limit=240)
                if hourly:
                    if current_kva is None:
                        current_kva = float(hourly[-1]["load_kva"])
                    if temp_c is None:
                        temp_c = float(hourly[-1]["temperature_c"])
                fc = build_feeder_horizon_forecast(
                    request.asset_id, feeder_meta, hourly, horizon_hours=request.horizon_hours
                )
                if fc.get("status") == "ok":
                    predicted_kva = predicted_kva if predicted_kva is not None else float(fc["peak_load_kva"])
                    if unc_low is None and fc["hourly_points"]:
                        peak_pt = max(fc["hourly_points"], key=lambda p: p["predicted_load_kva"])
                        unc_low = float(peak_pt["lower_bound_kva"])
                        unc_high = float(peak_pt["upper_bound_kva"])
                    evidence.append({"source": "electricity_ml Model 1", "supporting_evidence_ids": fc.get("supporting_evidence_ids", [])})

        # Incorporate main_ctx fallbacks & safe defaults
        rated_kva = float(rated_kva or main_ctx.get("rated_capacity_kva") or 1000.0)
        predicted_kva = float(predicted_kva if predicted_kva is not None else (current_kva if current_kva is not None else 0.0))
        current_kva = float(current_kva if current_kva is not None else predicted_kva)
        hist_alerts = int(hist_alerts if hist_alerts is not None else main_ctx.get("historical_overload_count", 0))

        # 3. Conflicting capacity records check (never silently pick one!)
        conflict_warning: str | None = None
        if request.conflicting_capacity_records_kva and len(request.conflicting_capacity_records_kva) > 1:
            chk = check_conflicting_capacity_records([
                {"source": f"record_{i+1}", "rated_capacity_kva": v}
                for i, v in enumerate(request.conflicting_capacity_records_kva)
            ])
            if chk["has_conflict"]:
                conflict_warning = chk["action"]
                rated_kva = min(chk["distinct_capacities_kva"])  # conservative lower bound for safety warning only
                evidence.append({"source": "capacity_conflict_guard", **chk})

        effective_cap_kva = round(
            max(1.0, rated_kva * (1.0 - request.planned_maintenance_derating_pct / 100.0)), 2
        )
        util_pct = round((predicted_kva / effective_cap_kva) * 100.0, 2)
        cur_util_pct = round((current_kva / effective_cap_kva) * 100.0, 2)
        shortfall_kva = round(max(0.0, predicted_kva - effective_cap_kva), 2)
        risk_level = classify_mock_risk_band(util_pct, med_thr, high_thr)
        timing = determine_overload_timing(cur_util_pct, util_pct, high_thr)

        # 4. Contributing factors
        factors = analyze_overload_causes(
            current_utilization_pct=cur_util_pct,
            predicted_utilization_pct=util_pct,
            rated_capacity_kva=rated_kva,
            effective_capacity_kva=effective_cap_kva,
            historical_overload_count=hist_alerts,
            planned_maintenance_derating_pct=request.planned_maintenance_derating_pct,
            weather_temp_c=temp_c,
            asset_condition=condition,
            sibling_utilization_spread_pct=sibling_spread,
            abnormal_consumption_flag=request.abnormal_consumption_flag,
            long_term_growth_pct=growth_pct,
            high_threshold_pct=high_thr,
        )

        # 5. Simulate & rank mitigation scenarios in consistent kVA units
        scenarios = simulate_mitigation_scenarios(
            asset_id=request.asset_id,
            predicted_load_kva=predicted_kva,
            rated_capacity_kva=rated_kva,
            effective_capacity_kva=effective_cap_kva,
            demand_reduction_targets_pct=request.demand_reduction_targets_pct,
            planned_maintenance_derating_pct=request.planned_maintenance_derating_pct,
            sibling_spread_pct=sibling_spread,
            medium_threshold_pct=med_thr,
            high_threshold_pct=high_thr,
        )
        ranked = rank_mitigation_scenarios(scenarios, is_overload=(risk_level.value == "HIGH"))

        # 6. Retrieve guidelines via RAG API (graceful unavailable fallback)
        rag_res = await self.rag_client.retrieve_guidelines(
            query=f"overload mitigation operating limits approval rules for {request.asset_id} {risk_level.value}",
            fallback_rule_ids=["POL01", "POL04", "POL07", "G06", "G07"],
        )
        rag_citations = [RagCitation(**c) for c in rag_res["citations"]]

        # 7. Staff recommendation (Field Coordination — never auto-dispatch!)
        req_level = 3 if risk_level.value == "HIGH" else (2 if risk_level.value == "MEDIUM" else 1)
        staff_plan = select_eligible_staff(
            staff_list=self.cmp_repo.get_staff(),
            required_level=req_level,
            feeder_id=request.asset_id if request.asset_type == "feeder" else None,
        )

        # 8. Block unauthorized actions
        unsafe_warnings = self._check_unauthorized_action(request.requested_action, request.query)

        # 9. Narrative explanation via existing LLMClient (Ollama Qwen 2.5 or fallback)
        top_opt = ranked[0] if ranked else None
        deterministic_explanation = (
            f"Asset {request.asset_id}: current load {current_kva:.1f} kVA ({cur_util_pct:.1f}%), "
            f"predicted peak {predicted_kva:.1f} kVA ({util_pct:.1f}% of {effective_cap_kva:.1f} kVA effective capacity; "
            f"shortfall {shortfall_kva:.1f} kVA; mock risk band {risk_level.value}; timing {timing.value}). "
            f"Top-ranked mitigation: {top_opt.title if top_opt else 'monitoring'} "
            f"(resulting utilization {top_opt.resulting_utilization_pct:.1f}% if applied). "
            "All physical actions require authorized engineer approval; no switching was executed."
        )
        llm_text = await self.llm_client.summarize_run({
            "module": "overload_mitigation_advisor",
            "asset_id": request.asset_id,
            "utilization_pct": util_pct,
            "shortfall_kva": shortfall_kva,
            "risk_level_mock": risk_level.value,
            "factors": [f.label for f in factors],
            "top_option": top_opt.title if top_opt else None,
            "rag_status": rag_res["status"],
        })

        return OverloadMitigationResponse(
            asset_id=request.asset_id,
            asset_type=request.asset_type,
            overload_timing=timing,
            current_load_kva=round(current_kva, 2),
            predicted_load_kva=round(predicted_kva, 2),
            uncertainty_low_kva=round(unc_low, 2) if unc_low is not None else None,
            uncertainty_high_kva=round(unc_high, 2) if unc_high is not None else None,
            rated_capacity_kva=round(rated_kva, 2),
            effective_capacity_kva=effective_cap_kva,
            utilization_pct=util_pct,
            current_utilization_pct=cur_util_pct,
            capacity_shortfall_kva=shortfall_kva,
            risk_level=risk_level,
            conflicting_capacity_warning=conflict_warning,
            probable_contributing_factors=factors,
            recommended_mitigation_options=ranked,
            estimated_impacts_summary={
                "baseline_utilization_pct": util_pct,
                "baseline_shortfall_kva": shortfall_kva,
                "options_eliminating_overload": [o.option_id for o in ranked if o.eliminates_overload],
                "best_immediate_option": next(
                    (o.option_id for o in ranked if "immediate" in o.implementation_horizon), None
                ),
            },
            staff_recommendation=staff_plan,
            supporting_evidence=evidence,
            rag_citations=rag_citations,
            rag_status=rag_res["status"],
            main_api_status=main_status,
            llm_explanation=llm_text or deterministic_explanation,
            llm_enriched=llm_text is not None,
            physical_actions_blocked=True,
            unauthorized_action_warnings=unsafe_warnings,
            assumptions=[
                "All calculations use consistent kVA units (power factor assumed ~0.92 where converting kW).",
                "Demonstration risk bands (LOW <70%, MEDIUM 70–<90%, HIGH >=90%) are MOCK thresholds.",
                "What-if demand reductions assume voluntary participation without forced disconnection.",
            ],
            uncertainty_and_limitations=[
                "Forecast uncertainty reflects synthetic prototype training data (cutoff 2026-12-22 IST).",
                "RAG citations fall back to local mock rules if RAG_SERVICE_URL is unconfigured or unavailable.",
                "No live SCADA/switching integration exists; physical work requires authorized engineers.",
            ],
            collaborating_agents=[
                "forecasting_agent",
                "asset_health_agent",
                "field_coordination_agent",
            ],
        )
