from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class OutageVerificationStatus(str, Enum):
    REPORTED = "reported"
    SUSPECTED = "suspected"
    CONFIRMED = "confirmed"
    REPAIR_REPORTED_PENDING = "repair_reported_pending_verification"
    RESTORATION_CONFIRMED = "restoration_confirmed"


class OutageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    feeder_id: Optional[str] = None
    transformer_id: Optional[str] = None
    area: Optional[str] = None
    event_type: str
    verification_status: str
    root_cause: Optional[str] = None
    affected_consumers: Optional[int] = None
    critical_service_impact: bool = False
    started_at: Optional[datetime] = None
    restored_at: Optional[datetime] = None
    last_verified_at: Optional[datetime] = None
    last_verified_source: Optional[str] = None
    has_conflict: bool = False


class RestorationApprovalRequest(BaseModel):
    reviewer_id: str = Field(..., min_length=1)
    reviewer_role: str = Field(..., pattern="^(employee|engineer|administrator)$")
    inspection_id: Optional[str] = None
    evidence_ids: List[str] = Field(default_factory=list)
    authorized_field_confirmation: bool = False
    rationale: Optional[str] = None


class ApprovalDecisionResponse(BaseModel):
    approval_id: str
    target_type: str
    target_id: str
    decision: str
    message: str
    requires_review: bool
    evidence_ids: List[str] = Field(default_factory=list)
