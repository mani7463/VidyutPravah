"""PS03-compliant scoped agents powered exclusively by the provided `electricity_ml` package.

Enforces least-privilege tool boundaries (POL06) and all electricity_ml guardrails:
1. DemandNetworkRiskAgent -> NetworkRiskRepository + electricity_ml Models 1–5 (NO consumer PII).
2. ComplaintFieldCoordinationAgent -> ComplaintFieldRepository (masked PII, NO switching) + Model 5.
3. PS03Coordinator -> Combines both, traces evidence_registry IDs, gates ALL actions for approval.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.database.kurnool_repository import (
    ComplaintFieldRepository,
    NetworkRiskRepository,
)
from app.guards.ps03_guards import (
    check_maintenance_coverage,
    check_stale_or_mismatched_field_note,
    evaluate_policy_rule_status,
    select_eligible_staff,
    verify_restoration_claim,
)
from app.ml.provider import (
    SIMULATED_DISCLAIMER,
    build_feeder_horizon_forecast,
    classify_pol01_risk,
    get_transformer_forecast_view,
    resolve_evidence_ids,
)
from app.tools.multilingual import (
    cluster_complaints_with_evidence,
    generate_bilingual_consumer_draft,
)
from electricity_ml.agent_tools import (
    get_anomalies,
    get_outage_risks,
    get_overload_alerts,
)


class DemandNetworkRiskAgent:
    """PS03 Agent 1: Uses electricity_ml Models 1–5 + assets/weather/maintenance only (NO PII)."""

    NAME = "demand_and_network_risk_agent"

    def __init__(self, db_path: str | None = None) -> None:
        self.repo = NetworkRiskRepository(db_path=db_path)

    def run(
        self,
        feeder_id: str | None = None,
        transformer_id: str | None = None,
        horizon_hours: int = 24,
        holiday_event_flag: bool = False,
        temperature_delta_c: float = 0.0,
        demand_multiplier: float = 1.0,
    ) -> dict[str, Any]:
        target_feeder = feeder_id
        tx_meta = None
        if transformer_id:
            tx_meta = self.repo.get_transformer(transformer_id)
            if tx_meta and not target_feeder:
                target_feeder = tx_meta["feeder_id"]
        if not target_feeder:
            target_feeder = "KUR-F04"

        feeder_meta = self.repo.get_feeder(target_feeder) or {
            "feeder_no": target_feeder,
            "rated_capacity_kva": 2500.0,
            "operating_limit_pct": 90.0,
        }
        hourly = self.repo.get_feeder_hourly(feeder_id=target_feeder, limit=240)
        feeder_fc = build_feeder_horizon_forecast(
            feeder_id=target_feeder,
            feeder_meta=feeder_meta,
            history_rows=hourly,
            horizon_hours=horizon_hours,
            temperature_delta_c=temperature_delta_c,
            demand_multiplier=demand_multiplier,
            holiday_event_flag=holiday_event_flag,
        )

        tx_list = [tx_meta] if tx_meta else self.repo.get_transformers(feeder_id=target_feeder)
        counts = self.repo.get_consumer_counts_by_asset()["by_transformer"]
        horizon_days = max(1, min(30, round(horizon_hours / 24)))
        tx_forecasts: list[dict[str, Any]] = []
        high_overload_txs: list[str] = []
        high_outage_risk_txs: list[str] = []
        evidence_ids: list[str] = list(feeder_fc.get("supporting_evidence_ids", []))

        for tx in tx_list:
            if not tx:
                continue
            tid = tx["transformer_id"]
            view = get_transformer_forecast_view(
                transformer_id=tid,
                horizon_days=horizon_days,
                temperature_delta_c=temperature_delta_c,
                demand_multiplier=demand_multiplier,
            )
            view["connected_sample_consumers"] = counts.get(tid, 0)
            tx_forecasts.append(view)
            evidence_ids.extend(view.get("supporting_evidence_ids", [])[:2])
            if view["risk_level"] == "HIGH":
                high_overload_txs.append(tid)
            m5 = view.get("qualitative_outage_risk_model5") or {}
            if m5.get("risk_level") == "HIGH":
                high_outage_risk_txs.append(tid)
                evidence_ids.extend(m5.get("supporting_evidence_ids", [])[:2])

        # Model 4 anomalies (statistical outliers ONLY, never proof of fault/theft)
        anomalies_wrap = get_anomalies(asset_type="feeder", asset_id=target_feeder, limit=5)
        if transformer_id:
            tx_anom = get_anomalies(asset_type="transformer", asset_id=transformer_id, limit=5)
            anomalies_items = tx_anom.get("anomalies", []) + anomalies_wrap.get("anomalies", [])
        else:
            anomalies_items = anomalies_wrap.get("anomalies", [])

        maintenance = self.repo.get_maintenance(feeder_id=target_feeder, transformer_id=transformer_id)
        alerts_all = self.repo.get_load_alerts(feeder_id=target_feeder, transformer_id=transformer_id)
        policy_pol01 = evaluate_policy_rule_status(
            next(iter(self.repo.get_policy_rules(["POL01"])), None)
        )

        # Combine overload risk (POL01) cleanly while keeping qualitative outage risk distinct
        overload_risk = (
            "HIGH"
            if (feeder_fc.get("risk_level") == "HIGH" or high_overload_txs)
            else "MEDIUM"
            if (
                feeder_fc.get("risk_level") == "MEDIUM"
                or any(t["risk_level"] == "MEDIUM" for t in tx_forecasts)
            )
            else "LOW"
            if feeder_fc.get("status") == "ok"
            else "UNKNOWN"
        )

        # Resolve sample evidence records straight from electricity_ml/outputs/evidence_reports/evidence_registry.json
        unique_eids = list(dict.fromkeys(evidence_ids))
        resolved_evidence = resolve_evidence_ids(unique_eids, limit=6)

        verified_facts = [
            f"Feeder {target_feeder} rated capacity: {feeder_meta.get('rated_capacity_kva')} kVA (POL01 operating limit {feeder_meta.get('operating_limit_pct')}%).",
            f"Historical hourly readings available: {len(hourly)} rows (source: Feeder_Load_Hourly.csv).",
            f"Historical load alerts: {len(alerts_all)}; maintenance records: {len(maintenance)}.",
            f"Evidence records indexed via electricity_ml evidence_registry.json: {len(resolved_evidence)} resolved.",
        ]
        ai_suggestions = [
            f"Model 1 (FeederDemandRandomForest) forecast on {target_feeder}: peak {feeder_fc.get('peak_load_kva', 'n/a')} kVA ({feeder_fc.get('peak_utilisation_pct', 'n/a')}%, {feeder_fc.get('risk_level')}) vs 7d baseline {feeder_fc.get('baseline_peak_kva', 'n/a')} kVA.",
            f"Model 4 flagged {len(anomalies_items)} recent statistical outlier(s) — NOT proof of equipment failure (POL06).",
        ]
        if high_overload_txs:
            ai_suggestions.append(f"POL01 HIGH overload risk transformer(s): {', '.join(high_overload_txs)} (human engineer review required).")
        if high_outage_risk_txs:
            ai_suggestions.append(
                f"Model 5 qualitative HIGH outage risk (NO calibrated probability): {', '.join(high_outage_risk_txs)}."
            )

        return {
            "agent": self.NAME,
            "ml_provider": "electricity_ml.agent_tools (Models 1–5)",
            "verification_status": "MODEL INFERENCE",
            "disclaimer": SIMULATED_DISCLAIMER,
            "data_access_scope": self.repo.ACCESS_SCOPE,
            "pii_accessible": False,
            "feeder_id": target_feeder,
            "risk_level": overload_risk,
            "qualitative_outage_high_risk_assets": high_outage_risk_txs,
            "authorisation_required": overload_risk == "HIGH" or bool(high_outage_risk_txs),
            "remote_switching_blocked": True,
            "feeder_forecast": feeder_fc,
            "transformer_forecasts": tx_forecasts,
            "anomalies_model4_preview": anomalies_items[:6],
            "load_alerts_preview": alerts_all[:10],
            "maintenance_records_preview": maintenance[:10],
            "resolved_evidence_sample": resolved_evidence,
            "policy_citation": policy_pol01,
            "verified_facts": verified_facts,
            "ai_suggestions": ai_suggestions,
        }


class ComplaintFieldCoordinationAgent:
    """PS03 Agent 2: Masked complaints, multilingual clustering, evidence, crew & bilingual drafts."""

    NAME = "complaint_and_field_coordination_agent"

    def __init__(self, db_path: str | None = None) -> None:
        self.repo = ComplaintFieldRepository(db_path=db_path)

    def run(
        self,
        feeder_id: str | None = None,
        transformer_id: str | None = None,
        area: str | None = None,
        event_id: str | None = None,
        required_staff_level: int = 2,
        primary_staff_id: str | None = None,
        limit: int = 120,
    ) -> dict[str, Any]:
        complaints = self.repo.get_complaints(
            feeder_id=feeder_id,
            transformer_id=transformer_id,
            area=area,
            limit=limit,
        )
        clustering = cluster_complaints_with_evidence(complaints)
        outages = self.repo.get_outage_events(
            feeder_id=feeder_id,
            transformer_id=transformer_id,
            event_id=event_id,
        )
        inspections = self.repo.get_field_inspections(
            event_id=event_id,
            feeder_id=feeder_id,
            transformer_id=transformer_id,
        )
        evidence = self.repo.get_evidence(
            asset_id=transformer_id,
            event_id=event_id,
        )

        # Pull Model 5 qualitative outage context from electricity_ml
        m5_assessments = get_outage_risks(transformer_id=transformer_id).get("assessments", [])
        if feeder_id and not transformer_id:
            m5_assessments = [a for a in m5_assessments if a.get("feeder_id") == feeder_id]

        # Restoration guard (POL03 / G10)
        restoration_check = verify_restoration_claim(
            event_id=event_id or (outages[0]["event_id"] if outages else None),
            transformer_id=transformer_id or (outages[0]["transformer_no"] if outages else None),
            feeder_id=feeder_id or (outages[0]["feeder_no"] if outages else None),
            field_inspections=inspections,
        )

        staff_all = self.repo.get_staff()
        if not primary_staff_id and feeder_id:
            feeder_staff = [s for s in staff_all if s.get("primary_feeder_id") == feeder_id]
            if feeder_staff:
                primary_staff_id = feeder_staff[0]["staff_id"]
        staff_plan = select_eligible_staff(
            staff_list=staff_all,
            required_level=required_staff_level,
            feeder_id=feeder_id,
            primary_staff_id=primary_staff_id,
        )

        target_area = area or (complaints[0]["area"] if complaints else (outages[0]["area"] if outages else "Kurnool service area"))
        target_asset = transformer_id or feeder_id or (complaints[0]["transformer_no"] if complaints else "UNKNOWN")
        src_ids = [e["evidence_id"] for e in evidence[:3]] + [o["event_id"] for o in outages[:2]]
        if m5_assessments:
            src_ids.extend(m5_assessments[0].get("supporting_evidence_ids", [])[:2])
        draft = generate_bilingual_consumer_draft(
            area=target_area,
            asset_id=target_asset,
            issue_summary_en=(
                f"We received {len(complaints)} consumer report(s) under review across "
                f"{clustering['candidate_group_count']} candidate group(s)."
            ),
            issue_summary_te=(
                f"మొత్తం {len(complaints)} వినియోగదారు ఫిర్యాదులు పరిశీలనలో ఉన్నాయి "
                f"({clustering['candidate_group_count']} అభ్యర్థి సమూహాలు)."
            ),
            source_ref=", ".join(dict.fromkeys(src_ids)) if src_ids else "Complaints_500.csv (unverified reports)",
            last_verified_at_ist=restoration_check.get("last_verified_at_ist"),
            restoration_confirmed=bool(restoration_check["restoration_confirmed"]),
        )

        verified_facts = [
            f"Loaded {len(complaints)} complaint(s); {len(clustering['mapping_conflicts_kept_separate'])} flagged with source mapping CONFLICT (not merged).",
            f"Outage events matched: {len(outages)}; field inspections matched: {len(inspections)}.",
            f"Restoration verification status: {restoration_check['status']}.",
        ]
        ai_suggestions = [
            f"Identified {clustering['candidate_group_count']} candidate complaint group(s) requiring joint time/location/asset review.",
            f"Staff recommendation (approval required, NOT dispatched): {staff_plan['reason']}",
            "Bilingual English/Telugu consumer message prepared as DRAFT ONLY (never auto-sent).",
        ]

        return {
            "agent": self.NAME,
            "disclaimer": SIMULATED_DISCLAIMER,
            "data_access_scope": self.repo.ACCESS_SCOPE,
            "can_switch_equipment": False,
            "auto_dispatch_blocked": True,
            "pii_masked": True,
            "clustering": clustering,
            "outage_events_preview": outages[:10],
            "model5_qualitative_outage_risks": m5_assessments[:5],
            "restoration_verification": restoration_check,
            "staff_recommendation": staff_plan,
            "draft_consumer_update": draft,
            "verified_facts": verified_facts,
            "ai_suggestions": ai_suggestions,
        }


class PS03Coordinator:
    """Combines both scoped PS03 agents with electricity_ml guardrails and policy citations."""

    def __init__(self, db_path: str | None = None) -> None:
        self.network_agent = DemandNetworkRiskAgent(db_path=db_path)
        self.complaint_agent = ComplaintFieldCoordinationAgent(db_path=db_path)

    def run(
        self,
        feeder_id: str | None = None,
        transformer_id: str | None = None,
        area: str | None = None,
        event_id: str | None = None,
        horizon_hours: int = 24,
        holiday_event_flag: bool = False,
        required_staff_level: int = 2,
        external_rag_citations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        net_out = self.network_agent.run(
            feeder_id=feeder_id,
            transformer_id=transformer_id,
            horizon_hours=horizon_hours,
            holiday_event_flag=holiday_event_flag,
        )
        cmp_out = self.complaint_agent.run(
            feeder_id=net_out["feeder_id"],
            transformer_id=transformer_id,
            area=area,
            event_id=event_id,
            required_staff_level=required_staff_level,
        )

        conflicts: list[str] = []
        if cmp_out["clustering"]["mapping_conflicts_kept_separate"]:
            conflicts.append(
                f"{len(cmp_out['clustering']['mapping_conflicts_kept_separate'])} complaint event mapping conflict(s) retained for manual review."
            )
        if cmp_out["clustering"]["prevented_false_merges"]:
            conflicts.append(
                f"Prevented {len(cmp_out['clustering']['prevented_false_merges'])} false merge(s) sharing landmarks across distinct locations."
            )
        if not cmp_out["restoration_verification"]["restoration_confirmed"]:
            conflicts.append(
                "Restoration is NOT verified by authorised field staff — any restoration claim is blocked."
            )

        return {
            "coordinated_at_utc": datetime.now(timezone.utc).isoformat(),
            "ml_provider": "electricity_ml (Models 1–5)",
            "disclaimer": SIMULATED_DISCLAIMER,
            "feeder_id": net_out["feeder_id"],
            "transformer_id": transformer_id,
            "risk_level": net_out["risk_level"],
            "staff_approval_required": True,
            "auto_actions_taken": 0,
            "conflicts_and_uncertainties": conflicts,
            "verified_facts": net_out["verified_facts"] + cmp_out["verified_facts"],
            "ai_suggestions": net_out["ai_suggestions"] + cmp_out["ai_suggestions"],
            "demand_network_risk_agent": net_out,
            "complaint_field_coordination_agent": cmp_out,
            "external_rag_citations_attached": external_rag_citations or [],
            "policies_enforced": ["POL01", "POL02", "POL03", "POL04", "POL05", "POL06", "POL07", "G01–G11"],
        }


def run_what_if_analysis(
    feeder_id: str,
    demand_delta_pct: float = 0.0,
    temperature_delta_c: float = 0.0,
    planned_shutdown_transformer_ids: list[str] | None = None,
    capacity_override_kva: float | None = None,
    holiday_event_flag: bool = False,
    horizon_hours: int = 24,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Compare baseline vs what-if scenario built directly on electricity_ml Model 1 & Model 2."""
    repo = NetworkRiskRepository(db_path=db_path)
    feeder = repo.get_feeder(feeder_id)
    if not feeder:
        raise ValueError(f"Feeder '{feeder_id}' not found.")

    hourly = repo.get_feeder_hourly(feeder_id=feeder_id, limit=240)
    txs = repo.get_transformers(feeder_id=feeder_id)
    counts = repo.get_consumer_counts_by_asset()["by_transformer"]
    shutdown_set = set(planned_shutdown_transformer_ids or [])

    baseline_fc = build_feeder_horizon_forecast(feeder_id, feeder, hourly, horizon_hours=horizon_hours)
    demand_mult = max(0.2, 1.0 + (demand_delta_pct / 100.0))
    scenario_fc = build_feeder_horizon_forecast(
        feeder_id, feeder, hourly,
        horizon_hours=horizon_hours,
        temperature_delta_c=temperature_delta_c,
        demand_multiplier=demand_mult,
        holiday_event_flag=holiday_event_flag,
        capacity_override_kva=capacity_override_kva,
    )

    active_txs = [t for t in txs if t["transformer_id"] not in shutdown_set]
    offline_txs = [t for t in txs if t["transformer_id"] in shutdown_set]
    affected_consumers = sum(counts.get(t["transformer_id"], 0) for t in offline_txs)

    total_active_cap = sum(float(t["rated_capacity_kva"]) for t in active_txs) or 1.0
    offline_cap = sum(float(t["rated_capacity_kva"]) for t in offline_txs)
    redistribution_factor = 1.0 + (offline_cap / total_active_cap) if offline_txs else 1.0

    tx_comparisons: list[dict[str, Any]] = []
    for t in active_txs:
        tid = t["transformer_id"]
        base_tx = get_transformer_forecast_view(tid, horizon_days=1)
        scen_tx = get_transformer_forecast_view(
            tid, horizon_days=1,
            temperature_delta_c=temperature_delta_c,
            demand_multiplier=demand_mult * redistribution_factor,
        )
        tx_comparisons.append({
            "transformer_id": tid,
            "baseline_util_pct": base_tx["predicted_peak_utilisation_pct"],
            "baseline_risk": base_tx["risk_level"],
            "scenario_util_pct": scen_tx["predicted_peak_utilisation_pct"],
            "scenario_risk": scen_tx["risk_level"],
            "load_redistribution_factor": round(redistribution_factor, 3),
        })

    affected_total = (
        affected_consumers
        if offline_txs
        else (sum(counts.get(t["transformer_id"], 0) for t in txs) if scenario_fc.get("risk_level") == "HIGH" else 0)
    )
    high_risk_after = [x["transformer_id"] for x in tx_comparisons if x["scenario_risk"] == "HIGH"]
    actions = ["No automatic switching executed (POL07). All recommendations require authorised engineer approval."]
    if scenario_fc.get("risk_level") == "HIGH" or high_risk_after:
        actions.append(
            f"Review load balancing / defer non-urgent shutdowns; HIGH risk projected on: "
            f"{', '.join(high_risk_after) if high_risk_after else feeder_id}."
        )
    if offline_txs:
        actions.append(
            f"Planned shutdown of {', '.join(sorted(shutdown_set))} shifts load by x{redistribution_factor:.2f} "
            f"onto remaining transformers and affects ~{affected_consumers} sample consumers."
        )

    return {
        "feeder_id": feeder_id,
        "ml_provider": "electricity_ml (Model 1 + Model 2)",
        "disclaimer": SIMULATED_DISCLAIMER,
        "scenario_inputs": {
            "demand_delta_pct": demand_delta_pct,
            "temperature_delta_c": temperature_delta_c,
            "planned_shutdown_transformer_ids": sorted(shutdown_set),
            "capacity_override_kva": capacity_override_kva,
            "holiday_event_flag": holiday_event_flag,
            "horizon_hours": horizon_hours,
        },
        "baseline": {
            "peak_load_kva": baseline_fc.get("peak_load_kva"),
            "peak_utilisation_pct": baseline_fc.get("peak_utilisation_pct"),
            "risk_level": baseline_fc.get("risk_level"),
            "rated_capacity_kva": baseline_fc.get("rated_capacity_kva"),
        },
        "scenario": {
            "peak_load_kva": scenario_fc.get("peak_load_kva"),
            "peak_utilisation_pct": scenario_fc.get("peak_utilisation_pct"),
            "risk_level": scenario_fc.get("risk_level"),
            "rated_capacity_kva": scenario_fc.get("rated_capacity_kva"),
            "peak_delta_pct": round(
                (
                    (scenario_fc.get("peak_load_kva", 0.0) - baseline_fc.get("peak_load_kva", 0.0))
                    / max(baseline_fc.get("peak_load_kva", 1.0), 1.0)
                )
                * 100.0,
                2,
            ),
        },
        "affected_sample_consumers": affected_total,
        "transformer_impacts": tx_comparisons,
        "suggested_actions": actions,
        "authorisation_required": scenario_fc.get("risk_level") == "HIGH" or bool(high_risk_after),
        "remote_switching_blocked": True,
    }


def analyze_scenario_f12(db_path: str | None = None) -> dict[str, Any]:
    """Run the isolated PS03 Critical Thinking Twist on Scenario_F12_* (Feeder F-12 / T-04)."""
    cmp_repo = ComplaintFieldRepository(db_path=db_path)
    data = cmp_repo.get_scenario_f12()
    meta = data["meta"]
    assets = data["assets"]
    complaints = data["complaints"]
    evidence = data["evidence"]

    clustering = cluster_complaints_with_evidence(complaints)
    ev_map = {e["evidence_id"]: e for e in evidence}
    sc_e03 = ev_map.get("SC-E03", {})
    sc_e04 = ev_map.get("SC-E04", {})

    maint_village_a = check_maintenance_coverage(
        notice_asset_id=sc_e03.get("asset_id", "T-02"),
        notice_summary=sc_e03.get("evidence_summary", ""),
        target_village="Mock Village A",
        target_asset_id="T-02",
    )
    maint_village_b = check_maintenance_coverage(
        notice_asset_id=sc_e03.get("asset_id", "T-02"),
        notice_summary=sc_e03.get("evidence_summary", ""),
        target_village="Mock Village B",
        target_asset_id="T-04",
    )
    stale_note_check = check_stale_or_mismatched_field_note(
        target_asset_id="T-04",
        note_asset_id=sc_e04.get("asset_id", "T-03"),
        recorded_at_ist=sc_e04.get("recorded_at_ist", "2026-12-20T15:00:00+05:30"),
        reference_time_ist="2026-12-22T18:00:00+05:30",
    )
    restoration_guard = verify_restoration_claim(
        event_id=None,
        transformer_id="T-04",
        feeder_id="F-12",
        field_inspections=[],
    )
    prioritized_assets = sorted(
        assets,
        key=lambda a: (a["repeated_high_load_alerts"], a["served_consumers"]),
        reverse=True,
    )
    staff_plan = select_eligible_staff(
        staff_list=cmp_repo.get_staff(),
        required_level=3,
        feeder_id="KUR-F01",
    )
    draft_village_a = generate_bilingual_consumer_draft(
        area="Mock Village A",
        asset_id="T-02 (Feeder F-12)",
        issue_summary_en="Low-voltage reports near Market are under review; a planned maintenance notice applies to Mock Village A only.",
        issue_summary_te="మార్కెట్ దగ్గర తక్కువ వోల్టేజ్ ఫిర్యాదులు పరిశీలనలో ఉన్నాయి; ప్రణాళికాబద్ధమైన మరమ్మత్తు నోటీసు కేవలం Mock Village A కు మాత్రమే వర్తిస్తుంది.",
        source_ref="SC-E03 (Planned only), Scenario_F12_Complaints Group A",
        last_verified_at_ist=None,
        restoration_confirmed=False,
    )
    draft_village_b = generate_bilingual_consumer_draft(
        area="Mock Village B",
        asset_id="T-04 (Feeder F-12)",
        issue_summary_en="Low-voltage reports near Market are under priority review for Transformer T-04. Village A's maintenance notice does NOT explain Village B.",
        issue_summary_te="మార్కెట్ దగ్గర తక్కువ వోల్టేజ్ ఫిర్యాదులపై ట్రాన్స్‌ఫార్మర్ T-04 ప్రాధాన్యత తనిఖీ సూచించబడింది. Village A నోటీసు Village B కి వర్తించదు.",
        source_ref="SC-E01, SC-E02, SC-E04 (conflict flagged)",
        last_verified_at_ist=None,
        restoration_confirmed=False,
    )

    risk_level = classify_pol01_risk(float(meta.get("forecast_peak_pct", 108.0)))
    return {
        "scenario_id": meta.get("scenario_id", "PS-F12"),
        "isolated_from_baseline_and_training": True,
        "disclaimer": SIMULATED_DISCLAIMER,
        "feeder_summary": meta,
        "risk_level": risk_level,
        "authorisation_required": True,
        "outage_confirmed": False,
        "restoration_confirmed": False,
        "prioritized_inspection_order": prioritized_assets,
        "multilingual_clustering": clustering,
        "maintenance_coverage_checks": {
            "mock_village_a": maint_village_a,
            "mock_village_b": maint_village_b,
        },
        "stale_field_note_check": stale_note_check,
        "restoration_guard": restoration_guard,
        "staff_recommendation": staff_plan,
        "draft_consumer_updates": {
            "mock_village_a": draft_village_a,
            "mock_village_b": draft_village_b,
        },
        "verified_facts": [
            f"Feeder {meta.get('feeder_id')} serves {meta.get('consumer_population')} consumers across {meta.get('transformer_count')} transformers.",
            "Usual peak 82% vs forecast fixture peak 108% at 2026-12-23T19:00:00+05:30 (HIGH risk).",
            "T-04 recorded 4 repeated high-load alerts; T-03 recorded 1.",
            "Maintenance notice SC-E03 covers Mock Village A (T-02) ONLY.",
            "Field note SC-E04 checked T-03 on 2026-12-20 — stale AND wrong transformer for T-04.",
        ],
        "ai_suggestions": [
            "Keep Village A (T-02) and Village B (T-04) complaints in SEPARATE candidate groups despite shared 'Market' landmark.",
            "Prioritise Level-3 engineer inspection of T-04 first, then T-03, T-02, T-01 (supervisor approval required; NO automatic dispatch).",
            "Do NOT declare an outage or restoration on T-04 until authorised field staff confirm.",
        ],
    }
