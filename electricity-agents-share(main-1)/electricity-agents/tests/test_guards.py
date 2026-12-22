"""Unit tests for validation, conflict detection, and approval policy guards."""

from __future__ import annotations

from app.guards.approval import ApprovalGuard
from app.guards.conflicts import ConflictGuard
from app.guards.validation import ValidationGuard
from app.schemas.agent_schemas import AgentRunRequest
from app.schemas.common import ActionType, AgentName, ConflictType, Severity
from app.schemas.domain_schemas import ProposedAction


def test_validation_guard_rejects_missing_asset_and_bad_horizon(test_env):
    guard = ValidationGuard(test_env["repo"])
    res = guard.validate_run_request(
        AgentRunRequest(asset_id="NON-EXISTENT-999", horizon_hours=24)
    )
    assert res.is_valid is False
    assert any(i.code == "ASSET_NOT_FOUND" for i in res.issues)

    res_ok = guard.validate_run_request(
        AgentRunRequest(asset_id="TX-NORTH-201", horizon_hours=24)
    )
    assert res_ok.is_valid is True


def test_conflict_guard_detects_duplicate_outage_and_crew_capacity(test_env):
    guard = ConflictGuard(test_env["repo"])
    actions = [
        ProposedAction(
            action_id="ACT-1",
            action_type=ActionType.CREATE_OUTAGE,
            source_agent=AgentName.OUTAGE,
            title="Duplicate outage on TX-NORTH-201",
            description="Test duplicate outage",
            target_asset_id="TX-NORTH-201",
            severity=Severity.HIGH,
        ),
        ProposedAction(
            action_id="ACT-2",
            action_type=ActionType.CREW_DISPATCH,
            source_agent=AgentName.FIELD_COORDINATION,
            title="Overbook CREW-IND-03",
            description="Crew already at max capacity",
            target_asset_id="TX-IND-101",
            target_crew_id="CREW-IND-03",
            required_certifications=["high_voltage"],
            severity=Severity.HIGH,
        ),
        ProposedAction(
            action_id="ACT-3",
            action_type=ActionType.CREW_DISPATCH,
            source_agent=AgentName.FIELD_COORDINATION,
            title="Wrong cert crew",
            description="Meter crew lacks high_voltage",
            target_asset_id="TX-NORTH-201",
            target_crew_id="CREW-MTR-05",
            required_certifications=["high_voltage"],
            severity=Severity.HIGH,
        ),
    ]
    res = guard.check_conflicts(actions)
    found_types = {c.conflict_type for c in res.conflicts}
    assert ConflictType.DUPLICATE_OUTAGE in found_types
    assert ConflictType.CREW_DOUBLE_BOOKING in found_types
    assert ConflictType.CERTIFICATION_GAP in found_types
    assert res.blocking_count >= 3


def test_approval_guard_gates_high_impact_and_low_confidence_actions(test_env):
    guard = ApprovalGuard(test_env["repo"])

    iso_action = ProposedAction(
        action_id="ACT-ISO",
        action_type=ActionType.FEEDER_DEENERGIZATION,
        source_agent=AgentName.ASSET_HEALTH,
        title="Isolate feeder",
        description="Emergency isolation",
        target_asset_id="FDR-NORTH-02",
        requires_deenergization=True,
        risk_score=0.92,
        severity=Severity.CRITICAL,
    )
    req = guard.evaluate_action(iso_action, [])
    assert req.requires_approval is True
    assert req.policy_rule == "HIGH_IMPACT_SWITCHING_POLICY"

    low_conf = ProposedAction(
        action_id="ACT-LOW",
        action_type=ActionType.CREW_DISPATCH,
        source_agent=AgentName.FIELD_COORDINATION,
        title="Dispatch crew with low confidence",
        description="Partial cert match",
        target_asset_id="TX-NORTH-201",
        target_crew_id="CREW-HV-01",
        confidence=0.45,
        severity=Severity.HIGH,
    )
    req_low = guard.evaluate_action(low_conf, [])
    assert req_low.requires_approval is True
    assert req_low.policy_rule == "LOW_CONFIDENCE_DISPATCH"

    safe = ProposedAction(
        action_id="ACT-SAFE",
        action_type=ActionType.UPDATE_COMPLAINT_STATUS,
        source_agent=AgentName.COMPLAINT,
        title="Mark triaged",
        description="Low risk update",
        confidence=0.95,
        risk_score=0.1,
    )
    assert guard.evaluate_action(safe, []).requires_approval is False
