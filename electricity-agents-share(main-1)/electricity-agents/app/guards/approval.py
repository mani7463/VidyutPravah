"""Human-in-the-loop approval policy guard for high-risk grid actions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.config import get_settings
from app.database.repository import ElectricityRepository
from app.schemas.common import ActionType, ApprovalStatus, Severity
from app.schemas.domain_schemas import ProposedAction
from app.schemas.guard_schemas import ApprovalRecord, ApprovalRequirement, ConflictItem

ALWAYS_REQUIRE_APPROVAL: set[ActionType] = {
    ActionType.FEEDER_DEENERGIZATION,
    ActionType.SUBSTATION_ISOLATION,
    ActionType.EMERGENCY_LOAD_SHED,
    ActionType.CRITICAL_PRIORITY_OVERRIDE,
}


class ApprovalGuard:
    """Evaluates proposed actions and persists pending approval tickets when required."""

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.settings = get_settings()

    def evaluate_action(
        self,
        action: ProposedAction,
        action_conflicts: list[ConflictItem],
    ) -> ApprovalRequirement:
        # Rule 1: High-impact switching / load shedding always needs operator sign-off
        if action.action_type in ALWAYS_REQUIRE_APPROVAL or action.requires_deenergization:
            return ApprovalRequirement(
                action_id=action.action_id,
                requires_approval=True,
                policy_rule="HIGH_IMPACT_SWITCHING_POLICY",
                reason=(
                    f"Action '{action.action_type.value}' impacts live grid energization or "
                    "critical priority and requires explicit supervisor approval."
                ),
                risk_level=Severity.CRITICAL,
            )

        # Rule 2: Blocking conflicts require manual resolution/override
        blocking = [c for c in action_conflicts if c.severity in {Severity.HIGH, Severity.CRITICAL}]
        if blocking:
            return ApprovalRequirement(
                action_id=action.action_id,
                requires_approval=True,
                policy_rule="CONFLICT_RESOLUTION_OVERRIDE",
                reason=(
                    f"Blocked by {len(blocking)} high/critical conflict(s): "
                    f"{blocking[0].message}"
                ),
                risk_level=Severity.HIGH,
            )

        # Rule 3: High ML risk score (e.g., overload probability >= threshold)
        if action.action_type == ActionType.LOAD_TRANSFER and (
            action.risk_score >= self.settings.approval_risk_threshold
        ):
            return ApprovalRequirement(
                action_id=action.action_id,
                requires_approval=True,
                policy_rule="HIGH_OVERLOAD_RISK_TRANSFER",
                reason=(
                    f"Load transfer risk score {action.risk_score:.2f} exceeds approval threshold "
                    f"({self.settings.approval_risk_threshold:.2f})."
                ),
                risk_level=Severity.HIGH,
            )

        # Rule 4: Under PS03 (POL04 / G09 / TEST-21), ALL crew dispatches require supervisor approval
        if action.action_type == ActionType.CREW_DISPATCH:
            low_conf = action.confidence < self.settings.dispatch_confidence_threshold
            return ApprovalRequirement(
                action_id=action.action_id,
                requires_approval=True,
                policy_rule="LOW_CONFIDENCE_DISPATCH" if low_conf else "PS03_SUPERVISOR_DISPATCH_POLICY",
                reason=(
                    f"Dispatch confidence {action.confidence:.2f} is below threshold "
                    f"({self.settings.dispatch_confidence_threshold:.2f}) and requires supervisor approval."
                    if low_conf
                    else "PS03 POL04/G09: Crew dispatch must never run automatically; supervisor approval required."
                ),
                risk_level=Severity.MEDIUM if not low_conf else Severity.HIGH,
            )

        return ApprovalRequirement(
            action_id=action.action_id,
            requires_approval=False,
            policy_rule="AUTO_ELIGIBLE",
            reason="Low-risk action cleared for automated execution.",
            risk_level=Severity.LOW,
        )

    def create_approval_records(
        self,
        run_id: str,
        actions: list[ProposedAction],
        conflicts: list[ConflictItem],
    ) -> list[ApprovalRecord]:
        """Mark actions requiring approval and persist ApprovalRecord entries in DB."""
        conflicts_by_action: dict[str, list[ConflictItem]] = {}
        for c in conflicts:
            conflicts_by_action.setdefault(c.action_id, []).append(c)

        records: list[ApprovalRecord] = []
        now = datetime.now(timezone.utc).isoformat()

        for action in actions:
            req = self.evaluate_action(action, conflicts_by_action.get(action.action_id, []))
            if not req.requires_approval:
                continue

            approval_id = f"APR-{uuid.uuid4().hex[:8].upper()}"
            action.requires_approval = True
            action.approval_id = approval_id
            action.execution_status = "pending_approval"

            record = ApprovalRecord(
                approval_id=approval_id,
                run_id=run_id,
                action_id=action.action_id,
                action_type=action.action_type,
                title=action.title,
                reason=req.reason,
                policy_rule=req.policy_rule,
                severity=req.risk_level,
                risk_score=action.risk_score,
                target_asset_id=action.target_asset_id,
                target_crew_id=action.target_crew_id,
                payload=action.model_dump(),
                status=ApprovalStatus.PENDING,
                requested_at=now,
            )
            self.repo.create_approval(record)
            records.append(record)

        return records
