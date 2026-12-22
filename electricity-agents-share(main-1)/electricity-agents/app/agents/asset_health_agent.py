"""Asset Health Agent powered by `electricity_ml` Models 2, 3, 4 & 5."""

from __future__ import annotations

from typing import Any

from app.agents.base import BaseAgent, make_action_id
from app.database.repository import ElectricityRepository
from app.ml.provider import get_transformer_forecast_view
from app.schemas.agent_schemas import AgentResult
from app.schemas.common import ActionType, AgentName, SEVERITY_RANK, Severity
from app.schemas.domain_schemas import ProposedAction
from electricity_ml.agent_tools import get_anomalies, get_outage_risks, get_overload_alerts


class AssetHealthAgent(BaseAgent):
    name = AgentName.ASSET_HEALTH

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()

    def execute(self, context: dict[str, Any]) -> AgentResult:
        requested = context.get("transformer_id") or context.get("asset_id")
        if requested and str(requested).startswith("KUR-F") and "-T" in str(requested):
            target_txs = [str(requested)]
        else:
            # Default to top qualitative outage risk transformers from Model 5
            high_out = [
                a["asset_id"]
                for a in get_outage_risks(risk_level="HIGH").get("assessments", [])
            ]
            target_txs = high_out[:5] or ["KUR-F04-T02", "KUR-F05-T03"]

        reports: list[dict[str, Any]] = []
        actions: list[ProposedAction] = []
        overall_sev = Severity.LOW

        for tid in target_txs:
            try:
                view = get_transformer_forecast_view(tid, horizon_days=1)
            except ValueError:
                continue
            anoms = get_anomalies(asset_type="transformer", asset_id=tid, limit=5).get("anomalies", [])
            m5 = view.get("qualitative_outage_risk_model5") or {}
            risk_lvl = view["risk_level"]
            m5_lvl = m5.get("risk_level", "LOW")
            sev = (
                Severity.HIGH if ("HIGH" in (risk_lvl, m5_lvl))
                else Severity.MEDIUM if ("MEDIUM" in (risk_lvl, m5_lvl))
                else Severity.LOW
            )
            if SEVERITY_RANK[sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = sev

            reports.append({
                "transformer_id": tid,
                "overload_risk_level": risk_lvl,
                "predicted_peak_utilisation_pct": view["predicted_peak_utilisation_pct"],
                "qualitative_outage_risk_model5": m5_lvl,
                "anomaly_count_recent": len(anoms),
                "supporting_evidence_ids": view["supporting_evidence_ids"],
                "verification_status": "MODEL INFERENCE / SIMULATED",
            })

            if sev == Severity.HIGH:
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("HLT"),
                        action_type=ActionType.SCHEDULE_INSPECTION,
                        source_agent=self.name,
                        title=f"Supervisor-approved inspection recommended for {tid}",
                        description=(
                            f"electricity_ml overload={risk_lvl}, qualitative outage={m5_lvl}, "
                            f"{len(anoms)} outlier(s) (NOT proof of failure)."
                        ),
                        target_asset_id=None,
                        severity=Severity.HIGH,
                        confidence=0.86,
                        risk_score=0.75,
                        rationale="Traceable evidence from electricity_ml Models 2–5.",
                    )
                )

        summary = (
            f"Evaluated {len(reports)} transformer(s) using electricity_ml Models 2–5 "
            "(overload alerts, IsolationForest outliers, qualitative outage risk)."
        )
        return AgentResult(
            agent=self.name,
            summary=summary,
            severity=overall_sev,
            confidence=0.87,
            findings={
                "ml_provider": "electricity_ml Models 2–5",
                "reports": reports,
                "overload_alerts_total": len(get_overload_alerts().get("alerts", [])),
            },
            proposed_actions=actions,
        )
