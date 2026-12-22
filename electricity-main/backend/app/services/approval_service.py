from datetime import datetime, timezone
import uuid

from sqlalchemy.orm import Session

from app.database.models import ApprovalRecord, AuditLog
from app.database.repositories import ApprovalRepository
from app.schemas.assistant import ApprovalActionRequest
from app.schemas.outage import ApprovalDecisionResponse


BLOCKED_AUTO_ACTIONS = {
    "auto_dispatch",
    "switch_equipment",
    "remote_operate",
    "send_public_message",
    "alter_consumer_account",
}


class ApprovalService:
    """Human-in-the-loop review and audit log gate (spec pp.2, 4, TEST-21, TEST-22)."""

    def __init__(self, db: Session):
        self.repo = ApprovalRepository(db)

    def submit_decision(
        self,
        payload: ApprovalActionRequest,
        request_id: str,
    ) -> ApprovalDecisionResponse:
        approval_id = f"APR-{uuid.uuid4().hex[:10].upper()}"
        action_key = payload.requested_action.strip().lower()

        if action_key in BLOCKED_AUTO_ACTIONS:
            decision = "rejected"
            message = (
                f"Action '{payload.requested_action}' is blocked by policy. "
                "All operational switching, dispatch, account changes, and public messages "
                "require authorized manual staff execution."
            )
            requires_review = True
        else:
            decision = payload.decision
            message = f"Approval decision '{decision}' recorded for audit."
            requires_review = decision != "approved"

        record = ApprovalRecord(
            approval_id=approval_id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            requested_action=payload.requested_action,
            decision=decision,
            reviewer_id=payload.reviewer_id,
            reviewer_role=payload.reviewer_role,
            evidence_ids=payload.evidence_ids,
            rationale=payload.rationale,
            decided_at=datetime.now(timezone.utc),
        )
        self.repo.record_approval(record)
        self.repo.record_audit(
            AuditLog(
                request_id=request_id,
                actor_id=payload.reviewer_id,
                actor_role=payload.reviewer_role,
                action=f"approval_{decision}",
                entity_type=payload.target_type,
                entity_id=payload.target_id,
                details={
                    "approval_id": approval_id,
                    "requested_action": payload.requested_action,
                },
            )
        )
        return ApprovalDecisionResponse(
            approval_id=approval_id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            decision=decision,
            message=message,
            requires_review=requires_review,
            evidence_ids=payload.evidence_ids,
        )
