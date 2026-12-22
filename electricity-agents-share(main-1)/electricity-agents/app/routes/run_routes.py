"""Orchestrator runs, approval queue, individual agent triggers, and state endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from app.agents.meter_health_agent import MeterHealthAgent
from app.agents.orchestrator import GridOrchestrator
from app.agents.overload_mitigation_advisor import OverloadMitigationAdvisor
from app.database.repository import ElectricityRepository
from app.schemas.agent_schemas import (
    AgentRunRequest,
    AssetHealthRequest,
    ComplaintTriageRequest,
    FieldDispatchRequest,
    ForecastingAgentRequest,
    OrchestratorRunResponse,
    OutageInvestigationRequest,
    RunListItem,
)
from app.schemas.common import ApprovalStatus, WorkflowMode
from app.schemas.domain_schemas import Asset, Complaint, ComplaintCreate, Crew, Outage, WorkOrder
from app.schemas.guard_schemas import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    ApprovalRecord,
)
from app.schemas.meter_health import MeterHealthRequest, MeterHealthResponse
from app.schemas.overload_mitigation import (
    OverloadMitigationRequest,
    OverloadMitigationResponse,
)

router = APIRouter(prefix="/api/v1", tags=["Agents & Orchestrator"])


# ---------------------------------------------------------------- Orchestrator
@router.post("/runs", response_model=OrchestratorRunResponse)
async def run_orchestrator(payload: AgentRunRequest) -> OrchestratorRunResponse:
    """Execute a multi-agent workflow with validation, conflict detection, and approval guards."""
    return await GridOrchestrator().run(payload)


@router.get("/runs", response_model=list[RunListItem])
def list_runs(
    limit: int = Query(default=50, ge=1, le=200),
    run_status: str | None = Query(default=None, alias="status"),
) -> list[dict[str, Any]]:
    """List historical orchestrator runs."""
    return ElectricityRepository().list_agent_runs(limit=limit, status=run_status)


@router.get("/runs/approvals/pending", response_model=list[ApprovalRecord])
def list_pending_approvals() -> list[ApprovalRecord]:
    """List all pending human-in-the-loop approval tickets for frontend review."""
    return ElectricityRepository().list_approvals(status=ApprovalStatus.PENDING)


@router.get("/runs/{run_id}")
def get_run_detail(run_id: str) -> dict[str, Any]:
    """Retrieve full persisted trace, ML outputs, conflicts, and approvals for a run."""
    run = ElectricityRepository().get_agent_run(run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{run_id}' not found.",
        )
    return run


@router.post("/runs/{run_id}/approvals/{approval_id}", response_model=ApprovalDecisionResponse)
def decide_approval(
    run_id: str,
    approval_id: str,
    payload: ApprovalDecisionRequest,
) -> ApprovalDecisionResponse:
    """Approve or reject a gated high-risk action proposed by an agent run."""
    orchestrator = GridOrchestrator()
    try:
        updated, executed, exec_result, run_status = orchestrator.process_approval_decision(
            run_id=run_id,
            approval_id=approval_id,
            decision=payload.decision,
            decided_by=payload.decided_by,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return ApprovalDecisionResponse(
        approval=updated,
        executed=executed,
        execution_result=exec_result,
        run_status=run_status,
    )


# ------------------------------------------------------- Direct Agent Triggers
@router.post("/agents/complaints/triage", response_model=OrchestratorRunResponse)
async def triage_complaints(payload: ComplaintTriageRequest) -> OrchestratorRunResponse:
    """Run complaint triage (plus outage correlation and field coordination)."""
    req = AgentRunRequest(
        mode=WorkflowMode.COMPLAINT_TRIAGE,
        asset_id=payload.asset_id,
        complaint_ids=payload.complaint_ids,
        extra_context={"include_resolved": payload.include_resolved},
    )
    return await GridOrchestrator().run(req)


@router.post("/agents/outages/investigate", response_model=OrchestratorRunResponse)
async def investigate_outages(payload: OutageInvestigationRequest) -> OrchestratorRunResponse:
    """Investigate active outage(s) with root-cause tracing, asset health, and crew matching."""
    req = AgentRunRequest(
        mode=WorkflowMode.OUTAGE_RESPONSE,
        outage_id=payload.outage_id,
        asset_id=payload.asset_id,
    )
    return await GridOrchestrator().run(req)


@router.post("/agents/forecast", response_model=OrchestratorRunResponse)
async def run_forecast_agent(payload: ForecastingAgentRequest) -> OrchestratorRunResponse:
    """Run the Forecasting Agent directly."""
    req = AgentRunRequest(
        mode=WorkflowMode.FORECAST_ONLY,
        asset_id=payload.asset_id,
        horizon_hours=payload.horizon_hours,
    )
    return await GridOrchestrator().run(req)


@router.post("/agents/asset-health", response_model=OrchestratorRunResponse)
async def run_asset_health_agent(payload: AssetHealthRequest) -> OrchestratorRunResponse:
    """Run demand forecasting + anomaly detection + overload risk assessment."""
    req = AgentRunRequest(
        mode=WorkflowMode.ASSET_HEALTH_CHECK,
        asset_id=payload.asset_id,
        horizon_hours=payload.horizon_hours,
    )
    return await GridOrchestrator().run(req)


@router.post("/agents/dispatch", response_model=OrchestratorRunResponse)
async def run_field_dispatch(payload: FieldDispatchRequest) -> OrchestratorRunResponse:
    """Run the Field Coordination Agent to match crews for an incident."""
    req = AgentRunRequest(
        mode=WorkflowMode.FIELD_DISPATCH,
        asset_id=payload.asset_id,
        outage_id=payload.outage_id,
        extra_context={
            "severity": payload.severity.value,
            "required_certifications": payload.required_certifications,
            "dispatch_reason": payload.reason,
        },
    )
    return await GridOrchestrator().run(req)


@router.post("/agents/overload-mitigation", response_model=OverloadMitigationResponse)
async def run_overload_mitigation(payload: OverloadMitigationRequest) -> OverloadMitigationResponse:
    """Module 1: Analyze overload timing, causes, kVA shortfall, and ranked mitigation scenarios."""
    return await OverloadMitigationAdvisor().advise(payload)


@router.post("/agents/meter-health", response_model=MeterHealthResponse)
async def run_meter_health(payload: MeterHealthRequest) -> MeterHealthResponse:
    """Module 2: Smart-meter fault diagnostics (GBR + IsolationForest + physics checks + outage correlation)."""
    return await MeterHealthAgent().analyze(payload)


# ----------------------------------------- Standalone Grid State Endpoints
@router.get("/state/assets", response_model=list[Asset], tags=["Grid State"])
def list_assets(
    zone: str | None = Query(default=None),
    asset_type: str | None = Query(default=None),
) -> list[Asset]:
    return ElectricityRepository().list_assets(zone=zone, asset_type=asset_type)


@router.get("/state/assets/{asset_id}", response_model=Asset, tags=["Grid State"])
def get_asset(asset_id: str) -> Asset:
    asset = ElectricityRepository().get_asset(asset_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    return asset


@router.get("/state/complaints", response_model=list[Complaint], tags=["Grid State"])
def list_complaints(include_resolved: bool = Query(default=True)) -> list[Complaint]:
    return ElectricityRepository().list_complaints(include_resolved=include_resolved)


@router.post(
    "/state/complaints",
    response_model=Complaint,
    status_code=status.HTTP_201_CREATED,
    tags=["Grid State"],
)
def create_complaint(payload: ComplaintCreate) -> Complaint:
    repo = ElectricityRepository()
    if payload.asset_id and not repo.get_asset(payload.asset_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Asset '{payload.asset_id}' not found.",
        )
    return repo.create_complaint(payload)


@router.get("/state/outages", response_model=list[Outage], tags=["Grid State"])
def list_outages(active_only: bool = Query(default=False)) -> list[Outage]:
    return ElectricityRepository().list_outages(active_only=active_only)


@router.get("/state/crews", response_model=list[Crew], tags=["Grid State"])
def list_crews() -> list[Crew]:
    return ElectricityRepository().list_crews()


@router.get("/state/work-orders", response_model=list[WorkOrder], tags=["Grid State"])
def list_work_orders(active_only: bool = Query(default=False)) -> list[WorkOrder]:
    return ElectricityRepository().list_work_orders(active_only=active_only)
