"""Schemas for validation, conflict detection, and human-in-the-loop approvals."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.common import ActionType, ApprovalStatus, ConflictType, Severity


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str
    severity: Severity = Severity.HIGH


class ValidationResult(BaseModel):
    is_valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


class ConflictItem(BaseModel):
    conflict_id: str
    conflict_type: ConflictType
    severity: Severity
    action_id: str
    message: str
    conflicting_entity_id: str | None = None
    resolution_hint: str = ""


class ConflictCheckResult(BaseModel):
    has_conflicts: bool
    blocking_count: int = 0
    conflicts: list[ConflictItem] = Field(default_factory=list)


class ApprovalRequirement(BaseModel):
    action_id: str
    requires_approval: bool
    reason: str = ""
    policy_rule: str = ""
    risk_level: Severity = Severity.LOW


class ApprovalRecord(BaseModel):
    approval_id: str
    run_id: str
    action_id: str
    action_type: ActionType
    title: str
    reason: str
    policy_rule: str
    severity: Severity
    risk_score: float = Field(ge=0.0, le=1.0)
    target_asset_id: str | None = None
    target_crew_id: str | None = None
    payload: dict = Field(default_factory=dict)
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: str
    decided_at: str | None = None
    decided_by: str | None = None
    decision_notes: str | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: ApprovalStatus = Field(
        description="Must be 'approved' or 'rejected'."
    )
    decided_by: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=500)


class ApprovalDecisionResponse(BaseModel):
    approval: ApprovalRecord
    executed: bool = False
    execution_result: dict = Field(default_factory=dict)
    run_status: str
