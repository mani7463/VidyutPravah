"""Conflict detection guard for crews, outages, switching operations, and peak windows."""

from __future__ import annotations

import uuid
from typing import Any

from app.config import get_settings
from app.database.repository import ElectricityRepository
from app.schemas.common import ActionType, ConflictType, CrewStatus, Severity
from app.schemas.domain_schemas import ProposedAction
from app.schemas.guard_schemas import ConflictCheckResult, ConflictItem


class ConflictGuard:
    """Checks proposed actions against live grid state and peer actions in the same run."""

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()
        self.settings = get_settings()

    def check_conflicts(
        self,
        actions: list[ProposedAction],
        shared_context: dict[str, Any] | None = None,
    ) -> ConflictCheckResult:
        ctx = shared_context or {}
        conflicts: list[ConflictItem] = []

        active_outages = self.repo.list_outages(active_only=True)
        active_orders = self.repo.list_work_orders(active_only=True)
        peak_util_map: dict[str, float] = ctx.get("peak_utilization_by_asset", {})

        # Track crew allocations inside the same run so two actions don't double-book
        planned_crew_jobs: dict[str, int] = {}

        for action in actions:
            # 1. Duplicate outage check
            if action.action_type == ActionType.CREATE_OUTAGE and action.target_asset_id:
                existing = [o for o in active_outages if o.asset_id == action.target_asset_id]
                if existing:
                    conflicts.append(
                        ConflictItem(
                            conflict_id=f"CNF-{uuid.uuid4().hex[:6].upper()}",
                            conflict_type=ConflictType.DUPLICATE_OUTAGE,
                            severity=Severity.HIGH,
                            action_id=action.action_id,
                            conflicting_entity_id=existing[0].outage_id,
                            message=(
                                f"An active outage ({existing[0].outage_id}) already exists on "
                                f"asset {action.target_asset_id}."
                            ),
                            resolution_hint="Link complaints to the existing outage instead of opening a duplicate.",
                        )
                    )

            # 2. Crew double-booking & certification checks
            if action.target_crew_id:
                crew = self.repo.get_crew(action.target_crew_id)
                if crew:
                    already_planned = planned_crew_jobs.get(crew.crew_id, 0)
                    projected_jobs = crew.active_job_count + already_planned + 1
                    if crew.status == CrewStatus.OFF_SHIFT or projected_jobs > crew.max_concurrent_jobs:
                        conflicts.append(
                            ConflictItem(
                                conflict_id=f"CNF-{uuid.uuid4().hex[:6].upper()}",
                                conflict_type=ConflictType.CREW_DOUBLE_BOOKING,
                                severity=Severity.HIGH,
                                action_id=action.action_id,
                                conflicting_entity_id=crew.crew_id,
                                message=(
                                    f"Crew {crew.crew_id} is unavailable or exceeds capacity "
                                    f"(status={crew.status.value}, projected={projected_jobs}/{crew.max_concurrent_jobs})."
                                ),
                                resolution_hint="Reassign to backup available crew or wait for current job completion.",
                            )
                        )
                    else:
                        planned_crew_jobs[crew.crew_id] = already_planned + 1

                    missing = set(action.required_certifications) - set(crew.certifications)
                    if missing:
                        conflicts.append(
                            ConflictItem(
                                conflict_id=f"CNF-{uuid.uuid4().hex[:6].upper()}",
                                conflict_type=ConflictType.CERTIFICATION_GAP,
                                severity=Severity.CRITICAL,
                                action_id=action.action_id,
                                conflicting_entity_id=crew.crew_id,
                                message=(
                                    f"Crew {crew.crew_id} lacks required certifications: "
                                    f"{', '.join(sorted(missing))}."
                                ),
                                resolution_hint="Select a crew holding all required safety certifications.",
                            )
                        )

            # 3. Switching / de-energization conflict against existing work orders
            if (
                action.requires_deenergization
                or action.action_type
                in {ActionType.FEEDER_DEENERGIZATION, ActionType.SUBSTATION_ISOLATION}
            ) and action.target_asset_id:
                chain_ids = {a.asset_id for a in self.repo.get_upstream_chain(action.target_asset_id)}
                overlapping = [
                    wo
                    for wo in active_orders
                    if wo.asset_id in chain_ids or wo.asset_id == action.target_asset_id
                ]
                if overlapping:
                    conflicts.append(
                        ConflictItem(
                            conflict_id=f"CNF-{uuid.uuid4().hex[:6].upper()}",
                            conflict_type=ConflictType.SWITCHING_CONFLICT,
                            severity=Severity.CRITICAL,
                            action_id=action.action_id,
                            conflicting_entity_id=overlapping[0].work_order_id,
                            message=(
                                f"Switching/de-energization on {action.target_asset_id} conflicts "
                                f"with open work order {overlapping[0].work_order_id} on {overlapping[0].asset_id}."
                            ),
                            resolution_hint="Coordinate lockout/tagout clearance with the active crew before switching.",
                        )
                    )

            # 4. Planned inspection/maintenance during peak demand window
            if action.action_type == ActionType.SCHEDULE_INSPECTION and action.target_asset_id:
                peak_util = peak_util_map.get(action.target_asset_id)
                if (
                    peak_util is not None
                    and peak_util >= self.settings.peak_utilization_threshold
                    and action.requires_deenergization
                ):
                    conflicts.append(
                        ConflictItem(
                            conflict_id=f"CNF-{uuid.uuid4().hex[:6].upper()}",
                            conflict_type=ConflictType.PEAK_LOAD_MAINTENANCE,
                            severity=Severity.MEDIUM,
                            action_id=action.action_id,
                            conflicting_entity_id=action.target_asset_id,
                            message=(
                                f"De-energizing inspection on {action.target_asset_id} overlaps "
                                f"predicted peak demand ({peak_util:.1f}% utilization)."
                            ),
                            resolution_hint="Defer invasive maintenance to off-peak hours or perform live thermal scan.",
                        )
                    )

        blocking = sum(1 for c in conflicts if c.severity in {Severity.HIGH, Severity.CRITICAL})
        return ConflictCheckResult(
            has_conflicts=len(conflicts) > 0,
            blocking_count=blocking,
            conflicts=conflicts,
        )
