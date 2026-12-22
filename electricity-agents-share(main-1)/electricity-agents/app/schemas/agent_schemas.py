"""Schemas for individual agents and orchestrator run lifecycles."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import AgentName, RunStatus, Severity, WorkflowMode
from app.schemas.domain_schemas import ProposedAction
from app.schemas.guard_schemas import ApprovalRecord, ConflictItem, ValidationIssue


class AgentStepTrace(BaseModel):
    agent: AgentName
    status: str
    started_at: str
    duration_ms: float
    summary: str
    findings_count: int = 0
    actions_proposed: int = 0
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AgentResult(BaseModel):
    agent: AgentName
    status: str = "completed"
    summary: str
    severity: Severity = Severity.LOW
    confidence: float = Field(ge=0.0, le=1.0, default=0.85)
    findings: dict[str, Any] = Field(default_factory=dict)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    error: str | None = None


class AgentRunRequest(BaseModel):
    """Unified input accepted by the Orchestrator API."""

    mode: WorkflowMode = WorkflowMode.AUTO
    query: str = Field(
        default="",
        max_length=1500,
        description="Optional natural-language operator request used in auto routing mode.",
    )
    asset_id: str | None = None
    complaint_ids: list[str] | None = None
    outage_id: str | None = None
    horizon_hours: int = Field(default=24, ge=1, le=720)
    auto_execute_safe_actions: bool = Field(
        default=False,
        description="When true, non-gated low-risk actions (e.g. status updates) are applied immediately.",
    )
    notify_main_backend: bool = Field(
        default=False,
        description="When true and MAIN_BACKEND_URL is configured, posts the run summary back.",
    )
    requested_by: str = Field(default="frontend-operator", max_length=120)
    extra_context: dict[str, Any] = Field(default_factory=dict)


class OrchestratorRunResponse(BaseModel):
    run_id: str
    mode: WorkflowMode
    status: RunStatus
    started_at: str
    completed_at: str
    duration_ms: float
    overall_severity: Severity
    executive_summary: str
    llm_enriched: bool = False
    agents_executed: list[AgentName] = Field(default_factory=list)
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    validation_warnings: list[ValidationIssue] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)
    pending_approvals: list[ApprovalRecord] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    executed_actions: list[dict[str, Any]] = Field(default_factory=list)
    agent_traces: list[AgentStepTrace] = Field(default_factory=list)
    results_by_agent: dict[str, dict[str, Any]] = Field(default_factory=dict)
    backend_sync_status: str = "skipped"


class RunListItem(BaseModel):
    run_id: str
    mode: str
    status: str
    overall_severity: str
    executive_summary: str
    pending_approval_count: int = 0
    conflict_count: int = 0
    started_at: str
    completed_at: str | None = None
    requested_by: str


class ComplaintTriageRequest(BaseModel):
    complaint_ids: list[str] | None = None
    asset_id: str | None = None
    include_resolved: bool = False


class OutageInvestigationRequest(BaseModel):
    outage_id: str | None = None
    asset_id: str | None = None


class ForecastingAgentRequest(BaseModel):
    asset_id: str | None = None
    horizon_hours: int = Field(default=24, ge=1, le=720)


class AssetHealthRequest(BaseModel):
    asset_id: str | None = None
    horizon_hours: int = Field(default=24, ge=1, le=720)


class FieldDispatchRequest(BaseModel):
    asset_id: str | None = None
    outage_id: str | None = None
    severity: Severity = Severity.HIGH
    required_certifications: list[str] = Field(default_factory=list)
    reason: str = "Grid incident response"
