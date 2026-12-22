"""Module 2: Smart Meter Health Monitoring Agent.

Combines GradientBoostingRegressor expected consumption, IsolationForest anomaly
scoring, physics/data-quality consistency checks, and neighbourhood outage correlation.
Collaborates with Complaint and Outage agents and NEVER claims verified failure or
electricity theft without authorized field testing.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.clients.llm_client import LLMClient
from app.clients.main_client import MainBackendClient
from app.clients.rag_client import RagApiClient
from app.ml.meter_health.anomaly_detector import score_meter_anomalies
from app.ml.meter_health.consistency_checker import run_meter_consistency_checks
from app.ml.meter_health.consumption_forecast import fit_and_predict_consumption
from app.ml.meter_health.fault_classifier import classify_meter_health
from app.schemas.meter_health import (
    MeterAssessmentCategory,
    MeterHealthAssessment,
    MeterHealthRequest,
    MeterHealthResponse,
)
from app.tools.meter_tools import (
    compute_neighbourhood_outage_clusters,
    load_smart_meter_telemetry,
)


class MeterHealthAgent:
    """Specialized agent diagnosing suspected household smart-meter faults vs network events."""

    NAME = "meter_health_agent"

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path
        self.main_client = MainBackendClient()
        self.rag_client = RagApiClient(db_path=db_path)
        self.llm_client = LLMClient()

    async def analyze(
        self,
        request: MeterHealthRequest,
        shared_context: dict[str, Any] | None = None,
    ) -> MeterHealthResponse:
        # 1. Load telemetry (explicit payload -> Main API -> local synthetic CSV fixture)
        main_status = "explicit_request_payload"
        if request.readings is not None:
            raw_rows = [r.model_dump() for r in request.readings]
        else:
            main_status, remote_rows = await self.main_client.fetch_smart_meter_telemetry(
                meter_id=request.meter_id,
                transformer_id=request.transformer_id,
                feeder_id=request.feeder_id,
            )
            raw_rows = remote_rows if remote_rows is not None else load_smart_meter_telemetry()

        if not raw_rows:
            return MeterHealthResponse(
                analyzed_meter_count=0,
                main_api_status=main_status,
                llm_summary="No smart-meter telemetry records available for analysis.",
                limitations=["Empty telemetry input; no assessments produced."],
            )

        # 2. Fit consumption regressor + IsolationForest across FULL neighbourhood context first
        df_fc, fc_metrics = fit_and_predict_consumption(raw_rows)
        df_scored, anom_metrics = score_meter_anomalies(df_fc)
        tx_clusters = compute_neighbourhood_outage_clusters(df_scored)

        # Optional active outage asset set passed by OutageAgent in orchestrator context
        active_outage_assets: set[str] = set((shared_context or {}).get("active_outage_asset_ids", []))

        # 3. Filter target meters (keeping neighbourhood stats computed across all meters!)
        target_df = df_scored
        if request.meter_id:
            target_df = target_df[target_df["meter_id"] == request.meter_id]
        if request.transformer_id:
            target_df = target_df[target_df["transformer_id"] == request.transformer_id]
        if request.feeder_id:
            target_df = target_df[target_df["feeder_id"] == request.feeder_id]

        assessments: list[MeterHealthAssessment] = []
        cat_counts: Counter[str] = Counter()

        for meter_id, mdf in target_df.groupby("meter_id", sort=True):
            mdf = mdf.sort_values("timestamp").reset_index(drop=True)
            tx_id = str(mdf["transformer_id"].iloc[-1])
            feeder_id = str(mdf["feeder_id"].iloc[-1])
            n_rows = len(mdf)
            max_anom = float(mdf["ml_anomaly_score"].max())
            outage_cnt = int(mdf["outage_event"].fillna(False).astype(bool).sum())
            tx_info = tx_clusters.get(tx_id, {"total_meters": 1, "outage_meter_count": 0, "suspected_network_outage": False})
            linked_net = tx_id in active_outage_assets or feeder_id in active_outage_assets

            checks = run_meter_consistency_checks(mdf)
            category, causes, next_action, human_req = classify_meter_health(
                reading_count=n_rows,
                ml_anomaly_score=max_anom,
                checks=checks,
                outage_event_count=outage_cnt,
                neighbour_outage_count=tx_info["outage_meter_count"],
                neighbour_meter_count=tx_info["total_meters"],
                linked_network_outage=linked_net,
            )

            if not request.include_normal and category == MeterAssessmentCategory.NORMAL:
                continue

            exp_series = mdf["expected_interval_kwh"].dropna()
            obs_series = mdf["observed_interval_kwh"].dropna()
            res_series = mdf["prediction_residual_kwh"].dropna()
            exp_val = round(float(exp_series.iloc[-1]), 3) if not exp_series.empty else None
            obs_val = round(float(obs_series.iloc[-1]), 3) if not obs_series.empty else None
            res_val = round(float(res_series.iloc[-1]), 3) if not res_series.empty else None

            cat_counts[category.value] += 1
            assessments.append(
                MeterHealthAssessment(
                    meter_id=str(meter_id),
                    feeder_id=feeder_id,
                    transformer_id=tx_id,
                    assessment_category=category,
                    anomaly_score=round(max_anom, 4),
                    expected_consumption_kwh=exp_val,
                    observed_consumption_kwh=obs_val,
                    prediction_residual_kwh=res_val,
                    triggered_diagnostic_checks=checks,
                    probable_causes=causes,
                    supporting_evidence=[
                        {"source": "Smart_Meter_Telemetry.csv" if main_status != "connected" else "Main API", "readings_analyzed": n_rows},
                        {"source": "GradientBoostingRegressor", "expected_kwh": exp_val, "observed_kwh": obs_val},
                        {"source": "IsolationForest", "max_anomaly_score": round(max_anom, 4)},
                    ],
                    neighbourhood_correlation=tx_info,
                    recommended_next_action=next_action,
                    human_verification_required=human_req,
                    theft_allegation_blocked=True,
                )
            )

        outage_clusters = [v for v in tx_clusters.values() if v["suspected_network_outage"]]

        # 4. RAG guideline retrieval (graceful unavailable fallback)
        rag_res = await self.rag_client.retrieve_guidelines(
            query="smart meter fault inspection anomaly no theft allegation policy",
            fallback_rule_ids=["POL06", "G02", "G10", "G11"],
        )

        det_summary = (
            f"Analyzed {len(assessments)} smart meter(s): "
            f"{dict(cat_counts)}. "
            f"Detected {len(outage_clusters)} potential neighbourhood outage cluster(s). "
            "All fault/anomaly flags require authorized field verification; no theft accusations permitted."
        )
        llm_text = await self.llm_client.summarize_run({
            "module": "meter_health_agent",
            "analyzed_meters": len(assessments),
            "category_counts": dict(cat_counts),
            "network_outage_clusters": outage_clusters,
            "rag_status": rag_res["status"],
        })

        return MeterHealthResponse(
            analyzed_meter_count=len(assessments),
            category_counts=dict(cat_counts),
            assessments=assessments,
            network_outage_clusters=outage_clusters,
            model_metrics={"consumption_forecast": fc_metrics, "anomaly_detector": anom_metrics},
            main_api_status=main_status,
            rag_status=rag_res["status"],
            rag_citations=rag_res["citations"],
            llm_summary=llm_text or det_summary,
            llm_enriched=llm_text is not None,
            collaborating_agents=["complaint_agent", "outage_agent"],
            limitations=[
                "Smart_Meter_Telemetry.csv is a synthetic fixture for independent testing; fault labels are NOT real verified failures.",
                "Physical meter fault confirmation requires authorized field meter testing.",
                "Anomalies never prove electricity theft (POL06).",
            ],
        )
