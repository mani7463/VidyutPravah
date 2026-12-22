"""Complaint Triage Agent: hazard detection, severity scoring, and cluster discovery."""

from __future__ import annotations

from typing import Any

from app.agents.base import BaseAgent, make_action_id
from app.database.repository import ElectricityRepository
from app.schemas.agent_schemas import AgentResult
from app.schemas.common import (
    ActionType,
    AgentName,
    ComplaintStatus,
    SEVERITY_RANK,
    Severity,
)
from app.schemas.domain_schemas import ProposedAction
from app.tools.complaint_tools import ComplaintTools


class ComplaintAgent(BaseAgent):
    name = AgentName.COMPLAINT

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.tools = ComplaintTools(self.repo)

    def execute(self, context: dict[str, Any]) -> AgentResult:
        complaint_ids = context.get("complaint_ids")
        asset_id = context.get("asset_id")
        include_resolved = bool(context.get("include_resolved", False))

        complaints = self.tools.get_complaints(
            complaint_ids=complaint_ids,
            asset_id=asset_id,
            include_resolved=include_resolved,
        )

        # If filtering by asset_id yielded zero complaints, widen search to open complaints for context
        if not complaints and asset_id and not complaint_ids:
            complaints = self.tools.get_complaints(include_resolved=False)

        classified = [self.tools.classify_complaint(c) for c in complaints]
        clusters = self.tools.detect_clusters(complaints)
        hazards = [item for item in classified if item["is_safety_hazard"]]

        overall_sev = Severity.LOW
        actions: list[ProposedAction] = []
        dispatch_targets: list[dict[str, Any]] = context.setdefault("dispatch_targets", [])

        for item in classified:
            rec_sev = Severity(item["recommended_priority"])
            if SEVERITY_RANK[rec_sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = rec_sev

            if item["is_safety_hazard"]:
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("CMP"),
                        action_type=ActionType.ESCALATE_COMPLAINT,
                        source_agent=self.name,
                        title=f"Escalate safety hazard complaint {item['complaint_id']}",
                        description=(
                            f"Urgent safety hazard detected on {item['asset_id'] or item['zone']}: "
                            f"{', '.join(item['signals']) or item['category']}."
                        ),
                        target_asset_id=item["asset_id"],
                        target_complaint_ids=[item["complaint_id"]],
                        severity=Severity.CRITICAL,
                        confidence=0.92,
                        risk_score=0.85,
                        parameters={
                            "new_status": ComplaintStatus.ESCALATED.value,
                            "new_priority": Severity.CRITICAL.value,
                        },
                        rationale="Safety hazard keywords or category detected in customer report.",
                    )
                )
                if item["asset_id"]:
                    dispatch_targets.append(
                        {
                            "asset_id": item["asset_id"],
                            "severity": Severity.CRITICAL.value,
                            "reason": f"Safety hazard from {item['complaint_id']}",
                            "required_certifications": ["high_voltage"],
                            "source": "complaint_agent",
                        }
                    )
            elif item["recommended_priority"] != item["original_priority"]:
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("CMP"),
                        action_type=ActionType.UPDATE_COMPLAINT_STATUS,
                        source_agent=self.name,
                        title=f"Reprioritize complaint {item['complaint_id']} to {rec_sev.value}",
                        description=f"Detected urgency signals: {', '.join(item['signals'])}.",
                        target_asset_id=item["asset_id"],
                        target_complaint_ids=[item["complaint_id"]],
                        severity=rec_sev,
                        confidence=0.86,
                        risk_score=0.25,
                        parameters={
                            "new_status": ComplaintStatus.TRIAGED.value,
                            "new_priority": rec_sev.value,
                        },
                        rationale="Automated urgency classification elevated priority.",
                    )
                )

        # Surface probable outages from complaint clusters
        for cluster in clusters:
            if cluster["probable_outage"]:
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("CLU"),
                        action_type=ActionType.TRIGGER_OUTAGE_INVESTIGATION,
                        source_agent=self.name,
                        title=f"Investigate complaint cluster on {cluster['group_key']}",
                        description=(
                            f"{cluster['complaint_count']} complaints ({cluster['supply_issue_count']} "
                            f"supply issues) clustered on {cluster['group_key']}."
                        ),
                        target_asset_id=cluster["asset_id"],
                        target_complaint_ids=cluster["complaint_ids"],
                        severity=Severity.CRITICAL if cluster["has_critical_facility"] else Severity.HIGH,
                        confidence=0.88,
                        risk_score=0.65 if cluster["has_critical_facility"] else 0.45,
                        parameters={"cluster": cluster},
                        rationale="Two or more supply-related complaints on the same grid asset.",
                    )
                )

        # Store findings in shared context for downstream agents
        context["complaint_findings"] = {
            "total_analyzed": len(classified),
            "safety_hazards": hazards,
            "clusters": clusters,
        }
        if not context.get("asset_id") and clusters and clusters[0].get("asset_id"):
            context["inferred_asset_id"] = clusters[0]["asset_id"]

        summary = (
            f"Triaged {len(classified)} complaint(s): "
            f"{len(hazards)} safety hazard(s), "
            f"{sum(1 for c in clusters if c['probable_outage'])} probable outage cluster(s)."
        )
        return AgentResult(
            agent=self.name,
            summary=summary,
            severity=overall_sev,
            confidence=0.89 if classified else 0.70,
            findings={
                "total_analyzed": len(classified),
                "safety_hazard_count": len(hazards),
                "probable_outage_clusters": [c for c in clusters if c["probable_outage"]],
                "all_clusters": clusters,
                "classifications": classified,
            },
            proposed_actions=actions,
        )
