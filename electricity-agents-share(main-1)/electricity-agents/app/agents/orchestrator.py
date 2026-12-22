"""Supervisor Orchestrator coordinating specialized agents, ML models, guards, and approvals."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.agents.asset_health_agent import AssetHealthAgent
from app.agents.base import BaseAgent
from app.agents.complaint_agent import ComplaintAgent
from app.agents.field_coordination_agent import FieldCoordinationAgent
from app.agents.forecasting_agent import ForecastingAgent
from app.agents.meter_health_agent import MeterHealthAgent
from app.agents.outage_agent import OutageAgent
from app.agents.overload_mitigation_advisor import OverloadMitigationAdvisor
from app.clients.llm_client import LLMClient
from app.clients.main_client import MainBackendClient
from app.database.repository import ElectricityRepository
from app.guards.approval import ApprovalGuard
from app.guards.conflicts import ConflictGuard
from app.guards.validation import ValidationGuard, sanitize_text
from app.schemas.agent_schemas import (
    AgentResult,
    AgentRunRequest,
    AgentStepTrace,
    OrchestratorRunResponse,
)
from app.schemas.common import (
    ActionType,
    AgentName,
    ApprovalStatus,
    ComplaintStatus,
    RunStatus,
    SEVERITY_RANK,
    Severity,
    WorkflowMode,
)
from app.schemas.domain_schemas import ProposedAction
from app.schemas.guard_schemas import ApprovalRecord
from app.schemas.meter_health import MeterHealthRequest
from app.schemas.overload_mitigation import OverloadMitigationRequest
from app.tools.outage_tools import OutageTools
from app.tools.staff_tools import StaffTools

logger = logging.getLogger(__name__)


class GridOrchestrator:
    """Routes operator requests through specialized agents, safety guards, and approval gates."""

    def __init__(
        self,
        repo: ElectricityRepository | None = None,
    ) -> None:
        self.repo = repo or ElectricityRepository()
        self.validation_guard = ValidationGuard(self.repo)
        self.conflict_guard = ConflictGuard(self.repo)
        self.approval_guard = ApprovalGuard(self.repo)
        self.llm_client = LLMClient()
        self.main_client = MainBackendClient(self.repo)
        self.outage_tools = OutageTools(self.repo)
        self.staff_tools = StaffTools(self.repo)

        self.agents: dict[AgentName, BaseAgent] = {
            AgentName.COMPLAINT: ComplaintAgent(self.repo),
            AgentName.FORECASTING: ForecastingAgent(self.repo),
            AgentName.ASSET_HEALTH: AssetHealthAgent(self.repo),
            AgentName.OUTAGE: OutageAgent(self.repo),
            AgentName.FIELD_COORDINATION: FieldCoordinationAgent(self.repo),
        }
        self.overload_advisor = OverloadMitigationAdvisor(db_path=self.repo.db_path)
        self.meter_health_agent = MeterHealthAgent(db_path=self.repo.db_path)

    def resolve_workflow(self, request: AgentRunRequest) -> tuple[WorkflowMode, list[AgentName]]:
        """Determine workflow mode and ordered agent execution pipeline."""
        mode = request.mode
        if mode == WorkflowMode.AUTO:
            q = (request.query or "").lower()
            if any(k in q for k in ("meter fault", "smart meter", "meter health", "stuck register", "comm fail", "zero consumption")):
                mode = WorkflowMode.METER_HEALTH_ANALYSIS
            elif any(k in q for k in ("mitigat", "demand reduction", "shortfall", "peak shift", "upgrade assessment")):
                mode = WorkflowMode.OVERLOAD_MITIGATION
            elif request.outage_id or any(k in q for k in ("outage", "blackout", "trip", "restore")):
                mode = WorkflowMode.OUTAGE_RESPONSE
            elif request.complaint_ids or any(
                k in q for k in ("complaint", "burning", "spark", "flicker")
            ):
                mode = WorkflowMode.FULL_GRID_CYCLE if ("risk" in q or "dispatch" in q) else WorkflowMode.COMPLAINT_TRIAGE
            elif any(k in q for k in ("forecast", "demand", "peak load")):
                mode = WorkflowMode.ASSET_HEALTH_CHECK if ("overload" in q or "health" in q or "anomaly" in q) else WorkflowMode.FORECAST_ONLY
            elif any(k in q for k in ("overload", "anomaly", "health", "temperature", "transformer")):
                mode = WorkflowMode.ASSET_HEALTH_CHECK
            elif any(k in q for k in ("dispatch", "crew", "staff", "assign")):
                mode = WorkflowMode.FIELD_DISPATCH
            else:
                mode = WorkflowMode.FULL_GRID_CYCLE

        pipelines: dict[WorkflowMode, list[AgentName]] = {
            WorkflowMode.FULL_GRID_CYCLE: [
                AgentName.COMPLAINT,
                AgentName.FORECASTING,
                AgentName.ASSET_HEALTH,
                AgentName.OUTAGE,
                AgentName.FIELD_COORDINATION,
            ],
            WorkflowMode.COMPLAINT_TRIAGE: [
                AgentName.COMPLAINT,
                AgentName.OUTAGE,
                AgentName.FIELD_COORDINATION,
            ],
            WorkflowMode.OUTAGE_RESPONSE: [
                AgentName.OUTAGE,
                AgentName.ASSET_HEALTH,
                AgentName.FIELD_COORDINATION,
            ],
            WorkflowMode.ASSET_HEALTH_CHECK: [
                AgentName.FORECASTING,
                AgentName.ASSET_HEALTH,
                AgentName.FIELD_COORDINATION,
            ],
            WorkflowMode.OVERLOAD_MITIGATION: [
                AgentName.FORECASTING,
                AgentName.ASSET_HEALTH,
                AgentName.FIELD_COORDINATION,
            ],
            WorkflowMode.METER_HEALTH_ANALYSIS: [
                AgentName.COMPLAINT,
                AgentName.OUTAGE,
            ],
            WorkflowMode.FORECAST_ONLY: [AgentName.FORECASTING],
            WorkflowMode.FIELD_DISPATCH: [AgentName.FIELD_COORDINATION],
        }
        return mode, pipelines[mode]

    def execute_action(self, action_data: dict[str, Any], run_id: str | None = None, actor: str = "system") -> dict[str, Any]:
        """Safely execute a validated action (either auto-eligible low-risk or supervisor-approved)."""
        atype = ActionType(action_data["action_type"])
        params = action_data.get("parameters", {})
        target_asset_id = action_data.get("target_asset_id")
        target_crew_id = action_data.get("target_crew_id")
        target_outage_id = action_data.get("target_outage_id")
        complaint_ids = action_data.get("target_complaint_ids", [])

        if atype in {ActionType.UPDATE_COMPLAINT_STATUS, ActionType.ESCALATE_COMPLAINT}:
            new_status = ComplaintStatus(params.get("new_status", ComplaintStatus.TRIAGED.value))
            new_priority = Severity(params["new_priority"]) if params.get("new_priority") else None
            updated = []
            for cid in complaint_ids:
                res = self.repo.update_complaint_status(cid, new_status, new_priority)
                if res:
                    updated.append(res.complaint_id)
            self.repo.record_audit("action_executed", "complaint", ",".join(updated), actor, params)
            return {"status": "executed", "updated_complaints": updated}

        if atype == ActionType.CREATE_OUTAGE and target_asset_id:
            asset = self.repo.get_asset(target_asset_id)
            if not asset:
                return {"status": "failed", "reason": f"Asset {target_asset_id} not found"}
            outage = self.outage_tools.create_outage_record(
                asset=asset,
                severity=Severity(action_data.get("severity", Severity.HIGH.value)),
                cause=params.get("cause", "Created by orchestrator"),
                related_complaint_ids=complaint_ids,
            )
            return {"status": "executed", "outage_id": outage.outage_id}

        if atype in {
            ActionType.CREW_DISPATCH,
            ActionType.SCHEDULE_INSPECTION,
            ActionType.LOAD_TRANSFER,
            ActionType.FEEDER_DEENERGIZATION,
            ActionType.SUBSTATION_ISOLATION,
            ActionType.EMERGENCY_LOAD_SHED,
        } and target_asset_id:
            wo = self.staff_tools.create_dispatch_work_order(
                asset_id=target_asset_id,
                crew_id=target_crew_id,
                action_type=atype.value,
                title=action_data.get("title", atype.value),
                description=action_data.get("description", ""),
                severity=Severity(action_data.get("severity", Severity.HIGH.value)),
                required_certifications=action_data.get("required_certifications", []),
                outage_id=target_outage_id,
                requires_deenergization=bool(action_data.get("requires_deenergization", False)),
                estimated_duration_hours=float(action_data.get("estimated_duration_hours", 2.0)),
                run_id=run_id,
            )
            return {"status": "executed", "work_order_id": wo.work_order_id, "crew_id": wo.crew_id}

        self.repo.record_audit("action_acknowledged", "action", action_data.get("action_id"), actor, action_data)
        return {"status": "acknowledged", "action_type": atype.value}

    def _build_deterministic_summary(
        self,
        mode: WorkflowMode,
        results: list[AgentResult],
        conflicts_count: int,
        approvals_count: int,
        overall_sev: Severity,
    ) -> str:
        parts = [f"Workflow '{mode.value}' completed with overall severity '{overall_sev.value}'."]
        parts.extend(r.summary for r in results)
        if conflicts_count:
            parts.append(f"Guardrails flagged {conflicts_count} operational conflict(s).")
        if approvals_count:
            parts.append(f"{approvals_count} high-risk action(s) held for supervisor approval.")
        return " ".join(parts)

    async def run(self, request: AgentRunRequest) -> OrchestratorRunResponse:
        run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
        started_at = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()

        clean_query = sanitize_text(request.query)
        mode, pipeline = self.resolve_workflow(request.model_copy(update={"query": clean_query}))

        # 1. Input Validation Guard
        input_validation = self.validation_guard.validate_run_request(request)
        if not input_validation.is_valid:
            completed_at = datetime.now(timezone.utc).isoformat()
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            resp = OrchestratorRunResponse(
                run_id=run_id,
                mode=mode,
                status=RunStatus.BLOCKED,
                started_at=started_at,
                completed_at=completed_at,
                duration_ms=duration_ms,
                overall_severity=Severity.HIGH,
                executive_summary=(
                    f"Run blocked by validation guard: {input_validation.issues[0].message}"
                ),
                validation_issues=input_validation.issues,
                validation_warnings=input_validation.warnings,
            )
            self.repo.save_agent_run(
                run_id=run_id,
                mode=mode.value,
                status=resp.status.value,
                overall_severity=resp.overall_severity.value,
                executive_summary=resp.executive_summary,
                requested_by=request.requested_by,
                request_data=request.model_dump(),
                response_data=resp.model_dump(),
                pending_approvals_cnt=0,
                conflicts_cnt=0,
                started_at=started_at,
                completed_at=completed_at,
            )
            return resp

        # 2. Persist initial 'running' row so approval FK references are always valid
        self.repo.save_agent_run(
            run_id=run_id,
            mode=mode.value,
            status=RunStatus.RUNNING.value,
            overall_severity=Severity.LOW.value,
            executive_summary="Run in progress...",
            requested_by=request.requested_by,
            request_data=request.model_dump(),
            response_data={"run_id": run_id, "mode": mode.value, "status": RunStatus.RUNNING.value},
            pending_approvals_cnt=0,
            conflicts_cnt=0,
            started_at=started_at,
            completed_at=None,
        )

        # 3. Execute specialized agents sequentially with shared context
        shared_context: dict[str, Any] = {
            "asset_id": request.asset_id,
            "complaint_ids": request.complaint_ids,
            "outage_id": request.outage_id,
            "horizon_hours": request.horizon_hours,
            "query": clean_query,
            **request.extra_context,
        }

        traces: list[AgentStepTrace] = []
        results: list[AgentResult] = []
        results_by_agent: dict[str, dict[str, Any]] = {}
        proposed_actions: list[ProposedAction] = []
        overall_sev = Severity.LOW

        for agent_name in pipeline:
            agent = self.agents[agent_name]
            result, trace = agent.run_with_trace(shared_context)
            traces.append(trace)
            results.append(result)
            results_by_agent[agent_name.value] = result.model_dump()
            proposed_actions.extend(result.proposed_actions)
            if SEVERITY_RANK[result.severity] > SEVERITY_RANK[overall_sev]:
                overall_sev = result.severity

        # 3b. Async specialized modules (Module 1: Overload Mitigation, Module 2: Meter Health)
        executed_pipeline = list(pipeline)
        if mode == WorkflowMode.OVERLOAD_MITIGATION:
            t_adv = time.perf_counter()
            adv_req = OverloadMitigationRequest(
                asset_id=request.asset_id or str(request.extra_context.get("asset_id") or "KUR-F04"),
                asset_type=str(request.extra_context.get("asset_type") or "feeder"),
                horizon_hours=request.horizon_hours,
                rated_capacity_kva=request.extra_context.get("rated_capacity_kva"),
                current_load_kva=request.extra_context.get("current_load_kva"),
                predicted_peak_kva=request.extra_context.get("predicted_peak_kva"),
                conflicting_capacity_records_kva=request.extra_context.get("conflicting_capacity_records_kva"),
                planned_maintenance_derating_pct=float(request.extra_context.get("planned_maintenance_derating_pct", 0.0)),
                demand_reduction_targets_pct=request.extra_context.get("demand_reduction_targets_pct") or [5.0, 10.0, 15.0, 20.0],
                historical_overload_count=request.extra_context.get("historical_overload_count"),
                weather_temp_c=request.extra_context.get("weather_temp_c"),
                asset_condition=request.extra_context.get("asset_condition"),
                sibling_utilization_spread_pct=request.extra_context.get("sibling_utilization_spread_pct"),
                abnormal_consumption_flag=bool(request.extra_context.get("abnormal_consumption_flag", False)),
                long_term_growth_pct=request.extra_context.get("long_term_growth_pct"),
                requested_action=request.extra_context.get("requested_action"),
                query=clean_query,
            )
            adv_res = await self.overload_advisor.advise(adv_req, shared_context)
            adv_dict = adv_res.model_dump()
            adv_sev = Severity.HIGH if adv_res.risk_level.value == "HIGH" else (Severity.MEDIUM if adv_res.risk_level.value == "MEDIUM" else Severity.LOW)
            if SEVERITY_RANK[adv_sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = adv_sev
            executed_pipeline.append(AgentName.OVERLOAD_MITIGATION_ADVISOR)
            results_by_agent[AgentName.OVERLOAD_MITIGATION_ADVISOR.value] = adv_dict
            results.append(AgentResult(
                agent=AgentName.OVERLOAD_MITIGATION_ADVISOR,
                summary=adv_res.llm_explanation,
                severity=adv_sev,
                findings=adv_dict,
            ))
            traces.append(AgentStepTrace(
                agent=AgentName.OVERLOAD_MITIGATION_ADVISOR,
                status="completed",
                started_at=datetime.now(timezone.utc).isoformat(),
                duration_ms=round((time.perf_counter() - t_adv) * 1000.0, 2),
                summary=adv_res.llm_explanation,
                findings_count=len(adv_res.recommended_mitigation_options),
                actions_proposed=0,
                data={"risk_level": adv_res.risk_level.value, "shortfall_kva": adv_res.capacity_shortfall_kva, "rag_status": adv_res.rag_status},
            ))

        elif mode == WorkflowMode.METER_HEALTH_ANALYSIS:
            t_mh = time.perf_counter()
            outage_findings = results_by_agent.get(AgentName.OUTAGE.value, {}).get("findings", {})
            active_ids = [
                inv.get("asset_id")
                for inv in outage_findings.get("investigations", [])
                if inv.get("asset_id")
            ]
            shared_context["active_outage_asset_ids"] = active_ids
            mh_req = MeterHealthRequest(
                meter_id=request.extra_context.get("meter_id"),
                transformer_id=request.extra_context.get("transformer_id"),
                feeder_id=request.extra_context.get("feeder_id"),
                readings=request.extra_context.get("readings"),
                include_normal=bool(request.extra_context.get("include_normal", True)),
                query=clean_query,
            )
            mh_res = await self.meter_health_agent.analyze(mh_req, shared_context)
            mh_dict = mh_res.model_dump()
            has_fault_or_out = any(
                a.assessment_category.value in {"METER_FAULT_SUSPECTED", "NETWORK_OUTAGE_SUSPECTED"}
                for a in mh_res.assessments
            )
            mh_sev = Severity.HIGH if has_fault_or_out else (Severity.MEDIUM if mh_res.analyzed_meter_count else Severity.LOW)
            if SEVERITY_RANK[mh_sev] > SEVERITY_RANK[overall_sev]:
                overall_sev = mh_sev
            executed_pipeline.append(AgentName.METER_HEALTH)
            results_by_agent[AgentName.METER_HEALTH.value] = mh_dict
            results.append(AgentResult(
                agent=AgentName.METER_HEALTH,
                summary=mh_res.llm_summary,
                severity=mh_sev,
                findings=mh_dict,
            ))
            traces.append(AgentStepTrace(
                agent=AgentName.METER_HEALTH,
                status="completed",
                started_at=datetime.now(timezone.utc).isoformat(),
                duration_ms=round((time.perf_counter() - t_mh) * 1000.0, 2),
                summary=mh_res.llm_summary,
                findings_count=mh_res.analyzed_meter_count,
                actions_proposed=0,
                data={"category_counts": mh_res.category_counts, "rag_status": mh_res.rag_status},
            ))

        # 3. Validate proposed actions + Conflict Guard + Approval Guard
        action_validation = self.validation_guard.validate_actions(proposed_actions)
        all_issues = [*input_validation.issues, *action_validation.issues]
        all_warnings = [*input_validation.warnings, *action_validation.warnings]

        conflict_result = self.conflict_guard.check_conflicts(proposed_actions, shared_context)
        approval_records: list[ApprovalRecord] = self.approval_guard.create_approval_records(
            run_id=run_id,
            actions=proposed_actions,
            conflicts=conflict_result.conflicts,
        )

        # 4. Optionally execute safe, non-gated actions
        executed_actions: list[dict[str, Any]] = []
        if request.auto_execute_safe_actions:
            for action in proposed_actions:
                if not action.requires_approval and not action.blocked:
                    exec_res = self.execute_action(
                        action.model_dump(), run_id=run_id, actor="orchestrator-auto"
                    )
                    action.execution_status = exec_res.get("status", "executed")
                    executed_actions.append(
                        {"action_id": action.action_id, "title": action.title, **exec_res}
                    )

        # 5. Synthesize executive summary (optional LLM enrichment with safe fallback)
        deterministic_summary = self._build_deterministic_summary(
            mode=mode,
            results=results,
            conflicts_count=len(conflict_result.conflicts),
            approvals_count=len(approval_records),
            overall_sev=overall_sev,
        )
        llm_summary = await self.llm_client.summarize_run(
            {
                "mode": mode.value,
                "overall_severity": overall_sev.value,
                "agent_summaries": {r.agent.value: r.summary for r in results},
                "conflicts": [c.message for c in conflict_result.conflicts],
                "pending_approvals": [a.title for a in approval_records],
            }
        )
        executive_summary = llm_summary or deterministic_summary

        run_status = RunStatus.PENDING_APPROVAL if approval_records else RunStatus.COMPLETED
        completed_at = datetime.now(timezone.utc).isoformat()
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        response = OrchestratorRunResponse(
            run_id=run_id,
            mode=mode,
            status=run_status,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            overall_severity=overall_sev,
            executive_summary=executive_summary,
            llm_enriched=llm_summary is not None,
            agents_executed=executed_pipeline,
            validation_issues=all_issues,
            validation_warnings=all_warnings,
            conflicts=conflict_result.conflicts,
            pending_approvals=approval_records,
            proposed_actions=proposed_actions,
            executed_actions=executed_actions,
            agent_traces=traces,
            results_by_agent=results_by_agent,
        )

        # 6. Persist run & audit trail
        self.repo.save_agent_run(
            run_id=run_id,
            mode=mode.value,
            status=run_status.value,
            overall_severity=overall_sev.value,
            executive_summary=executive_summary,
            requested_by=request.requested_by,
            request_data=request.model_dump(),
            response_data=response.model_dump(),
            pending_approvals_cnt=len(approval_records),
            conflicts_cnt=len(conflict_result.conflicts),
            started_at=started_at,
            completed_at=completed_at,
        )
        self.repo.record_audit(
            "run_completed",
            "agent_run",
            run_id,
            request.requested_by,
            {
                "mode": mode.value,
                "status": run_status.value,
                "severity": overall_sev.value,
                "pending_approvals": len(approval_records),
                "conflicts": len(conflict_result.conflicts),
            },
        )

        if request.notify_main_backend:
            sync_status = await self.main_client.push_agent_run(
                {
                    "run_id": run_id,
                    "mode": mode.value,
                    "status": run_status.value,
                    "overall_severity": overall_sev.value,
                    "executive_summary": executive_summary,
                    "pending_approval_count": len(approval_records),
                }
            )
            response.backend_sync_status = sync_status

        return response

    def process_approval_decision(
        self,
        run_id: str,
        approval_id: str,
        decision: ApprovalStatus,
        decided_by: str,
        notes: str = "",
    ) -> tuple[ApprovalRecord, bool, dict[str, Any], str]:
        """Approve or reject a pending action and update parent run status."""
        if decision not in {ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}:
            raise ValueError("Decision must be 'approved' or 'rejected'.")

        existing = self.repo.get_approval(approval_id)
        if not existing or existing.run_id != run_id:
            raise KeyError(f"Approval '{approval_id}' not found for run '{run_id}'.")
        if existing.status != ApprovalStatus.PENDING:
            raise RuntimeError(f"Approval '{approval_id}' was already decided ({existing.status.value}).")

        updated = self.repo.decide_approval(approval_id, decision, decided_by, notes)
        assert updated is not None

        executed = False
        exec_result: dict[str, Any] = {}
        if decision == ApprovalStatus.APPROVED:
            exec_result = self.execute_action(updated.payload, run_id=run_id, actor=decided_by)
            executed = exec_result.get("status") in {"executed", "acknowledged"}

        self.repo.record_audit(
            f"approval_{decision.value}",
            "approval_request",
            approval_id,
            decided_by,
            {"run_id": run_id, "notes": notes, "executed": executed},
        )

        remaining = [
            a
            for a in self.repo.list_approvals(run_id=run_id)
            if a.status == ApprovalStatus.PENDING
        ]
        new_run_status = (
            RunStatus.PENDING_APPROVAL.value if remaining else RunStatus.COMPLETED.value
        )
        self.repo.update_run_status(run_id, new_run_status, len(remaining))
        return updated, executed, exec_result, new_run_status
