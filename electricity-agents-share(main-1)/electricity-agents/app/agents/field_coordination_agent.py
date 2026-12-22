"""Field Coordination Agent: matches certified crews to prioritized incidents."""

from __future__ import annotations

from typing import Any

from app.agents.base import BaseAgent, make_action_id
from app.database.repository import ElectricityRepository
from app.schemas.agent_schemas import AgentResult
from app.schemas.common import ActionType, AgentName, SEVERITY_RANK, Severity
from app.schemas.domain_schemas import ProposedAction
from app.tools.asset_tools import AssetTools
from app.tools.staff_tools import StaffTools


class FieldCoordinationAgent(BaseAgent):
    name = AgentName.FIELD_COORDINATION

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.asset_tools = AssetTools(self.repo)
        self.staff_tools = StaffTools(self.repo)

    def execute(self, context: dict[str, Any]) -> AgentResult:
        raw_targets: list[dict[str, Any]] = list(context.get("dispatch_targets", []))

        # Support direct single-target dispatch calls
        if not raw_targets and context.get("asset_id"):
            raw_targets.append(
                {
                    "asset_id": context["asset_id"],
                    "outage_id": context.get("outage_id"),
                    "severity": str(context.get("severity", Severity.HIGH.value)),
                    "required_certifications": context.get("required_certifications") or ["high_voltage"],
                    "reason": context.get("dispatch_reason", "Targeted field dispatch"),
                    "source": "direct_request",
                }
            )

        # Deduplicate by asset_id keeping the highest severity and union of certifications
        merged: dict[str, dict[str, Any]] = {}
        for t in raw_targets:
            aid = t.get("asset_id")
            if not aid:
                continue
            sev = Severity(t.get("severity", Severity.MEDIUM.value))
            if aid not in merged:
                merged[aid] = {
                    "asset_id": aid,
                    "outage_id": t.get("outage_id"),
                    "severity": sev,
                    "required_certifications": set(t.get("required_certifications", [])),
                    "reasons": [t.get("reason", "Incident response")],
                }
            else:
                if SEVERITY_RANK[sev] > SEVERITY_RANK[merged[aid]["severity"]]:
                    merged[aid]["severity"] = sev
                if t.get("outage_id") and not merged[aid]["outage_id"]:
                    merged[aid]["outage_id"] = t["outage_id"]
                merged[aid]["required_certifications"].update(t.get("required_certifications", []))
                merged[aid]["reasons"].append(t.get("reason", "Incident response"))

        prioritized = sorted(
            merged.values(),
            key=lambda x: SEVERITY_RANK[x["severity"]],
            reverse=True,
        )

        # Track in-run virtual workload so multiple targets spread across crews intelligently
        virtual_loads: dict[str, int] = {}
        assignments: list[dict[str, Any]] = []
        actions: list[ProposedAction] = []
        overall_sev = Severity.LOW

        for target in prioritized:
            asset = self.asset_tools.get_asset(target["asset_id"])
            if not asset:
                continue
            sev: Severity = target["severity"]
            if SEVERITY_RANK[sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = sev
            req_certs = sorted(target["required_certifications"])
            ranked = self.staff_tools.rank_crews_for_asset(asset, req_certs)

            # Apply virtual capacity adjustment for prior assignments in this run
            adjusted = []
            for r in ranked:
                used = virtual_loads.get(r["crew_id"], 0)
                if r["active_job_count"] + used >= r["max_concurrent_jobs"]:
                    r = {**r, "has_capacity": False, "match_score": round(r["match_score"] * 0.25, 3)}
                adjusted.append(r)
            adjusted.sort(
                key=lambda item: (item["has_capacity"], not item["missing_certifications"], item["match_score"]),
                reverse=True,
            )

            best = adjusted[0] if adjusted else None
            backup = adjusted[1] if len(adjusted) > 1 else None
            if not best:
                continue

            virtual_loads[best["crew_id"]] = virtual_loads.get(best["crew_id"], 0) + 1
            confidence = best["match_score"]
            if best["missing_certifications"] or not best["has_capacity"]:
                confidence = min(confidence, 0.55)

            assignments.append(
                {
                    "asset_id": asset.asset_id,
                    "outage_id": target["outage_id"],
                    "severity": sev.value,
                    "required_certifications": req_certs,
                    "recommended_crew": best,
                    "backup_crew": backup,
                    "reasons": target["reasons"],
                }
            )

            actions.append(
                ProposedAction(
                    action_id=make_action_id("DSP"),
                    action_type=ActionType.CREW_DISPATCH,
                    source_agent=self.name,
                    title=f"Dispatch {best['name']} ({best['crew_id']}) to {asset.asset_id}",
                    description=(
                        f"ETA {best['eta_minutes']} min ({best['distance_km']} km), "
                        f"match score {best['match_score']:.2f}. "
                        f"Reasons: {'; '.join(dict.fromkeys(target['reasons']))}."
                    ),
                    target_asset_id=asset.asset_id,
                    target_crew_id=best["crew_id"],
                    target_outage_id=target["outage_id"],
                    severity=sev,
                    confidence=confidence,
                    risk_score=0.45 if sev in {Severity.HIGH, Severity.CRITICAL} else 0.20,
                    required_certifications=req_certs,
                    estimated_duration_hours=3.0 if sev == Severity.CRITICAL else 2.0,
                    parameters={"eta_minutes": best["eta_minutes"], "distance_km": best["distance_km"]},
                    rationale="Highest combined score across certification match, proximity, and capacity.",
                )
            )

        summary = (
            f"Prepared {len(assignments)} field crew dispatch recommendation(s)."
            if assignments
            else "No field dispatches required for the current run."
        )
        return AgentResult(
            agent=self.name,
            summary=summary,
            severity=overall_sev,
            confidence=0.86 if assignments else 0.80,
            findings={
                "dispatch_count": len(assignments),
                "assignments": assignments,
            },
            proposed_actions=actions,
        )
