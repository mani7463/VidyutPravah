from datetime import datetime, timezone
from typing import List, Optional
import uuid

from sqlalchemy.orm import Session

from app.database.models import ApprovalRecord, AuditLog, OutageEvent
from app.database.repositories import ApprovalRepository, OutageRepository
from app.schemas.outage import (
    ApprovalDecisionResponse,
    OutageVerificationStatus,
    RestorationApprovalRequest,
)


class OutageService:
    """Enforces evidence-backed outage verification rules (spec pp.12, 19, TEST-15..18, TEST-22)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = OutageRepository(db)
        self.approval_repo = ApprovalRepository(db)

    def list_outages(
        self,
        feeder_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> List[OutageEvent]:
        return self.repo.list_outages(feeder_id=feeder_id, status=status, limit=limit)

    def get_outage(self, event_id: str) -> Optional[OutageEvent]:
        return self.repo.get_by_id(event_id)

    def approve_restoration(
        self,
        event_id: str,
        payload: RestorationApprovalRequest,
        request_id: str,
    ) -> ApprovalDecisionResponse:
        """Block restoration confirmation unless authorized matching field evidence exists."""
        outage = self.repo.get_by_id(event_id)
        approval_id = f"APR-{uuid.uuid4().hex[:10].upper()}"

        if not outage:
            return ApprovalDecisionResponse(
                approval_id=approval_id,
                target_type="outage",
                target_id=event_id,
                decision="rejected",
                message="Outage event not found; restoration confirmation blocked.",
                requires_review=True,
                evidence_ids=payload.evidence_ids,
            )

        matching_inspection = self.repo.get_matching_authorized_inspection(
            event_id=event_id,
            inspection_id=payload.inspection_id,
        )

        # Strict non-negotiable rule (PS & TEST-22):
        # Never confirm restoration without authorized matching field evidence.
        if not payload.authorized_field_confirmation or not matching_inspection:
            approval = ApprovalRecord(
                approval_id=approval_id,
                target_type="outage",
                target_id=event_id,
                requested_action="confirm_restoration",
                decision="needs_review",
                reviewer_id=payload.reviewer_id,
                reviewer_role=payload.reviewer_role,
                evidence_ids=payload.evidence_ids,
                rationale=payload.rationale
                or "Blocked: missing matching authorized field inspection confirmation.",
                decided_at=datetime.now(timezone.utc),
            )
            self.approval_repo.record_approval(approval)
            self.approval_repo.record_audit(
                AuditLog(
                    request_id=request_id,
                    actor_id=payload.reviewer_id,
                    actor_role=payload.reviewer_role,
                    action="restoration_confirmation_blocked",
                    entity_type="outage",
                    entity_id=event_id,
                    details={"approval_id": approval_id, "reason": "unverified_field_evidence"},
                )
            )
            return ApprovalDecisionResponse(
                approval_id=approval_id,
                target_type="outage",
                target_id=event_id,
                decision="needs_review",
                message=(
                    "Restoration confirmation blocked: matching authorized field confirmation "
                    "is required before marking supply restored."
                ),
                requires_review=True,
                evidence_ids=payload.evidence_ids,
            )

        now = datetime.now(timezone.utc)
        outage.verification_status = OutageVerificationStatus.RESTORATION_CONFIRMED.value
        outage.restored_at = now
        outage.last_verified_at = now
        outage.last_verified_source = f"inspection:{matching_inspection.inspection_id}"
        self.db.commit()

        approval = ApprovalRecord(
            approval_id=approval_id,
            target_type="outage",
            target_id=event_id,
            requested_action="confirm_restoration",
            decision="approved",
            reviewer_id=payload.reviewer_id,
            reviewer_role=payload.reviewer_role,
            evidence_ids=payload.evidence_ids or [matching_inspection.inspection_id],
            rationale=payload.rationale,
            decided_at=now,
        )
        self.approval_repo.record_approval(approval)
        self.approval_repo.record_audit(
            AuditLog(
                request_id=request_id,
                actor_id=payload.reviewer_id,
                actor_role=payload.reviewer_role,
                action="restoration_confirmed",
                entity_type="outage",
                entity_id=event_id,
                details={"approval_id": approval_id, "inspection_id": matching_inspection.inspection_id},
            )
        )
        return ApprovalDecisionResponse(
            approval_id=approval_id,
            target_type="outage",
            target_id=event_id,
            decision="approved",
            message="Restoration confirmed with matching authorized field evidence.",
            requires_review=False,
            evidence_ids=approval.evidence_ids or [],
        )
