"""Outage Agent: correlates active outages, complaint clusters, anomalies, and upstream topology."""

from __future__ import annotations

from typing import Any

from app.agents.base import BaseAgent, make_action_id
from app.database.repository import ElectricityRepository
from app.schemas.agent_schemas import AgentResult
from app.schemas.common import ActionType, AgentName, OutageStatus, SEVERITY_RANK, Severity
from app.schemas.domain_schemas import ProposedAction
from app.tools.asset_tools import AssetTools
from app.tools.outage_tools import OutageTools


class OutageAgent(BaseAgent):
    name = AgentName.OUTAGE

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.asset_tools = AssetTools(self.repo)
        self.outage_tools = OutageTools(self.repo)

    def execute(self, context: dict[str, Any]) -> AgentResult:
        outage_id = context.get("outage_id")
        asset_id = context.get("asset_id")

        if outage_id:
            target = self.outage_tools.get_outage(outage_id)
            active_outages = [target] if target else []
        else:
            active_outages = self.outage_tools.list_outages(active_only=True, asset_id=asset_id)
            if not active_outages and asset_id:
                active_outages = self.outage_tools.list_outages(active_only=True)

        complaint_clusters = context.get("complaint_findings", {}).get("clusters", [])
        health_by_asset = context.get("asset_health_by_asset", {})
        dispatch_targets: list[dict[str, Any]] = context.setdefault("dispatch_targets", [])

        overall_sev = Severity.LOW
        actions: list[ProposedAction] = []
        investigations: list[dict[str, Any]] = []
        total_customers_affected = 0

        for outage in active_outages:
            if SEVERITY_RANK[outage.severity] > SEVERITY_RANK[overall_sev]:
                overall_sev = outage.severity
            total_customers_affected += outage.affected_customers

            corr = self.outage_tools.correlate_upstream_root_cause(outage.asset_id, active_outages)
            asset = self.asset_tools.get_asset(outage.asset_id)
            etr_hours = (
                self.outage_tools.estimate_restoration_hours(asset, outage.severity)
                if asset
                else 3.0
            )
            health = health_by_asset.get(outage.asset_id)

            investigations.append(
                {
                    "outage_id": outage.outage_id,
                    "asset_id": outage.asset_id,
                    "zone": outage.zone,
                    "status": outage.status.value,
                    "severity": outage.severity.value,
                    "affected_customers": outage.affected_customers,
                    "cause": outage.cause,
                    "estimated_restoration_hours": etr_hours,
                    "assigned_crew_id": outage.assigned_crew_id,
                    "root_cause_analysis": corr,
                    "critical_loads_impacted": corr["critical_loads"],
                    "linked_asset_health_index": health["health_index"] if health else None,
                    "related_complaint_ids": outage.related_complaint_ids,
                }
            )

            # Request dispatch if no crew is assigned yet
            if outage.status == OutageStatus.DETECTED or not outage.assigned_crew_id:
                certs = ["switching", "high_voltage"]
                if asset and asset.asset_type.value == "transformer":
                    certs.append("transformer")
                dispatch_targets.append(
                    {
                        "asset_id": outage.asset_id,
                        "outage_id": outage.outage_id,
                        "severity": outage.severity.value,
                        "reason": f"Unassigned active outage {outage.outage_id}",
                        "required_certifications": certs,
                        "source": "outage_agent",
                    }
                )

            # If a critical asset with hospital/data-center load is impacted, recommend priority override
            if corr["critical_loads"] and outage.severity == Severity.CRITICAL:
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("OVR"),
                        action_type=ActionType.CRITICAL_PRIORITY_OVERRIDE,
                        source_agent=self.name,
                        title=f"Declare critical restoration priority for {outage.outage_id}",
                        description=(
                            f"Outage impacts critical load(s): {', '.join(corr['critical_loads'])} "
                            f"({outage.affected_customers} customers affected)."
                        ),
                        target_asset_id=outage.asset_id,
                        target_outage_id=outage.outage_id,
                        severity=Severity.CRITICAL,
                        confidence=0.91,
                        risk_score=0.88,
                        rationale="Critical infrastructure impacted during active outage.",
                    )
                )

        # Check complaint clusters that have no existing outage record
        active_asset_ids = {o.asset_id for o in active_outages}
        unlogged_clusters: list[dict[str, Any]] = []
        for cluster in complaint_clusters:
            aid = cluster.get("asset_id")
            if cluster.get("probable_outage") and aid and aid not in active_asset_ids:
                unlogged_clusters.append(cluster)
                sev = Severity.CRITICAL if cluster["has_critical_facility"] else Severity.HIGH
                if SEVERITY_RANK[sev] > SEVERITY_RANK[overall_sev]:
                    overall_sev = sev
                actions.append(
                    ProposedAction(
                        action_id=make_action_id("OUT"),
                        action_type=ActionType.CREATE_OUTAGE,
                        source_agent=self.name,
                        title=f"Open probable outage ticket on {aid}",
                        description=(
                            f"Correlated {cluster['complaint_count']} complaints on {aid} "
                            "with no active outage record."
                        ),
                        target_asset_id=aid,
                        target_complaint_ids=cluster["complaint_ids"],
                        severity=sev,
                        confidence=0.82,
                        risk_score=0.60,
                        parameters={
                            "cause": "Unlogged outage inferred from clustered customer complaints"
                        },
                        rationale="Probable hidden outage detected by Complaint Agent.",
                    )
                )

        summary = (
            f"Investigated {len(investigations)} active outage(s) affecting {total_customers_affected} "
            f"customer(s); identified {len(unlogged_clusters)} unlogged probable outage cluster(s)."
        )
        return AgentResult(
            agent=self.name,
            summary=summary,
            severity=overall_sev,
            confidence=0.88 if investigations else 0.78,
            findings={
                "active_outage_count": len(investigations),
                "total_customers_affected": total_customers_affected,
                "investigations": investigations,
                "unlogged_clusters": unlogged_clusters,
            },
            proposed_actions=actions,
        )
