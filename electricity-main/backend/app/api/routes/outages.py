from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.models import FieldInspection
from app.database.repositories import OperationsRepository, OutageRepository
from app.dependencies import get_db, get_request_id, require_roles

router = APIRouter(prefix="/outages", tags=["Outages"])


class InspectionCreateRequest(BaseModel):
    asset_id: str
    findings: str = Field(..., min_length=5, max_length=2000)
    authorized_confirmation: bool = False
    evidence_id: Optional[str] = None


class RestorationApprovalRequest(BaseModel):
    inspection_id: Optional[str] = None
    evidence_ids: List[str] = Field(default_factory=list)
    authorized_field_confirmation: bool = False
    rationale: Optional[str] = None


@router.get("", response_model=List[Dict[str, Any]])
def list_outages(
    feeder_id: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OutageRepository(db).list_outages(feeder_id=feeder_id, status=status_filter, limit=limit)


@router.get("/{event_id}", response_model=Dict[str, Any])
def get_outage(event_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    row = OutageRepository(db).get_by_id(event_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Outage '{event_id}' not found.")
    return OutageRepository.serialize(row)


@router.post("/{event_id}/inspections", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def log_field_inspection(
    event_id: str,
    payload: InspectionCreateRequest,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    outage = OutageRepository(db).get_by_id(event_id)
    if not outage:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Outage '{event_id}' not found.")

    insp_id = f"INSP-{uuid.uuid4().hex[:8].upper()}"
    approval_status = "approved" if (user["role"] == "administrator" and payload.authorized_confirmation) else "pending"
    rec = FieldInspection(
        inspection_id=insp_id,
        asset_id=payload.asset_id,
        event_id=event_id,
        employee_id=user["sub"],
        inspected_at_ist=datetime.now(timezone.utc),
        findings=payload.findings,
        authorized_confirmation=payload.authorized_confirmation,
        approval_status=approval_status,
        evidence_id=payload.evidence_id,
    )
    db.add(rec)
    db.commit()
    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="field_inspection_logged",
        entity_type="outage",
        entity_id=event_id,
        details={"inspection_id": insp_id, "asset_id": payload.asset_id, "approval_status": approval_status},
        request_id=request_id,
    )
    return {
        "inspection_id": insp_id,
        "event_id": event_id,
        "asset_id": payload.asset_id,
        "approval_status": approval_status,
        "authorized_confirmation": payload.authorized_confirmation,
    }


@router.post("/{event_id}/approve-restoration", response_model=Dict[str, Any])
def approve_restoration(
    event_id: str,
    payload: RestorationApprovalRequest,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Strict TEST-22 gate: blocks restoration confirmation without matching authorized field inspection."""
    repo = OutageRepository(db)
    ops = OperationsRepository(db)
    outage = repo.get_by_id(event_id)
    approval_id = f"APR-{uuid.uuid4().hex[:10].upper()}"

    if not outage:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Outage '{event_id}' not found.")

    matching = repo.get_matching_authorized_inspection(event_id=event_id, inspection_id=payload.inspection_id)
    if not payload.authorized_field_confirmation or not matching:
        ops.record_approval(
            approval_id=approval_id,
            target_type="outage",
            target_id=event_id,
            requested_action="confirm_restoration",
            decision="needs_review",
            reviewer_id=user["sub"],
            reviewer_role=user["role"],
            evidence_ids=payload.evidence_ids,
            rationale=payload.rationale or "Blocked: missing matching authorized field inspection confirmation.",
        )
        ops.log_audit(
            actor_id=user["sub"],
            actor_role=user["role"],
            action="restoration_confirmation_blocked",
            entity_type="outage",
            entity_id=event_id,
            request_id=request_id,
        )
        return {
            "approval_id": approval_id,
            "target_id": event_id,
            "decision": "needs_review",
            "requires_review": True,
            "message": "Restoration confirmation blocked: matching authorized field confirmation is required.",
        }

    now = datetime.now(timezone.utc)
    outage.restoration_status = "RESTORATION_CONFIRMED"
    outage.verification_state = "AUTHORIZED_FIELD_CONFIRMED"
    outage.last_verified_at_ist = now
    outage.verified_by_employee_id = user["sub"]
    db.commit()

    ops.record_approval(
        approval_id=approval_id,
        target_type="outage",
        target_id=event_id,
        requested_action="confirm_restoration",
        decision="approved",
        reviewer_id=user["sub"],
        reviewer_role=user["role"],
        evidence_ids=payload.evidence_ids or [matching.inspection_id],
        rationale=payload.rationale,
    )
    return {
        "approval_id": approval_id,
        "target_id": event_id,
        "decision": "approved",
        "requires_review": False,
        "message": "Restoration confirmed with matching authorized field evidence.",
    }
