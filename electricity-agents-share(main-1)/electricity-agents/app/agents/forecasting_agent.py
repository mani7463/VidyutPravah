"""Forecasting Agent powered by the provided `electricity_ml` Model 1."""

from __future__ import annotations

from typing import Any

from app.agents.base import BaseAgent, make_action_id
from app.config import get_settings
from app.database.kurnool_repository import NetworkRiskRepository
from app.database.repository import ElectricityRepository
from app.ml.provider import build_feeder_horizon_forecast
from app.schemas.agent_schemas import AgentResult
from app.schemas.common import ActionType, AgentName, SEVERITY_RANK, Severity
from app.schemas.domain_schemas import ProposedAction
from electricity_ml.agent_tools import get_feeder_forecast


class ForecastingAgent(BaseAgent):
    name = AgentName.FORECASTING

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.net_repo = NetworkRiskRepository(db_path=self.repo.db_path)
        self.settings = get_settings()

    def execute(self, context: dict[str, Any]) -> AgentResult:
        horizon_hours = int(context.get("horizon_hours", self.settings.forecast_horizon_default_hours))
        requested_id = context.get("feeder_id") or context.get("asset_id")

        # If caller passes a Kurnool feeder ID (KUR-F*), use full horizon projection; else summarize all 8 feeders
        if requested_id and str(requested_id).startswith("KUR-F") and len(str(requested_id)) <= 8:
            target_ids = [str(requested_id)]
        else:
            target_ids = [f["feeder_id"] for f in get_feeder_forecast().get("forecasts", [])][:5]

        peak_util_map: dict[str, float] = context.setdefault("peak_utilization_by_asset", {})
        overall_sev = Severity.LOW
        actions: list[ProposedAction] = []
        summaries: list[dict[str, Any]] = []

        for fid in target_ids:
            meta = self.net_repo.get_feeder(fid) or {"feeder_no": fid, "rated_capacity_kva": 2500.0}
            hist = self.net_repo.get_feeder_hourly(feeder_id=fid, limit=240)
            fc = build_feeder_horizon_forecast(fid, meta, hist, horizon_hours=horizon_hours)
            if fc.get("status") != "ok":
                continue
            peak_util = float(fc["peak_utilisation_pct"])
            peak_util_map[fid] = peak_util
            sev = (
                Severity.HIGH if fc["risk_level"] == "HIGH"
                else Severity.MEDIUM if fc["risk_level"] == "MEDIUM"
                else Severity.LOW
            )
            if SEVERITY_RANK[sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = sev
            summaries.append({
                "feeder_id": fid,
                "peak_load_kva": fc["peak_load_kva"],
                "peak_utilisation_pct": peak_util,
                "baseline_peak_kva": fc["baseline_peak_kva"],
                "risk_level": fc["risk_level"],
                "supporting_evidence_ids": fc["supporting_evidence_ids"],
                "model_name": fc["model_name"],
            })
            if fc["risk_level"] == "HIGH":
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("FC"),
                        action_type=ActionType.LOAD_TRANSFER,
                        source_agent=self.name,
                        title=f"Review load transfer for {fid} (engineer approval required)",
                        description=f"electricity_ml Model 1 projects {peak_util:.1f}% utilisation.",
                        target_asset_id=None,
                        severity=Severity.HIGH,
                        confidence=0.85,
                        risk_score=0.85,
                        rationale="POL01 >=90% utilisation threshold.",
                    )
                )

        summary = (
            f"Forecasted {len(summaries)} feeder(s) via electricity_ml Model 1 over {horizon_hours}h."
            if summaries
            else "No feeder forecasts available."
        )
        return AgentResult(
            agent=self.name,
            summary=summary,
            severity=overall_sev,
            confidence=0.88,
            findings={"ml_provider": "electricity_ml Model 1", "forecasts": summaries},
            proposed_actions=actions,
        )
