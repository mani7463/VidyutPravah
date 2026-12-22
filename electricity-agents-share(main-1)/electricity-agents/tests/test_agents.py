"""Tests for specialized agents and orchestrator using `electricity_ml`."""

from __future__ import annotations

import asyncio

from app.agents.asset_health_agent import AssetHealthAgent
from app.agents.complaint_agent import ComplaintAgent
from app.agents.field_coordination_agent import FieldCoordinationAgent
from app.agents.forecasting_agent import ForecastingAgent
from app.agents.orchestrator import GridOrchestrator
from app.agents.outage_agent import OutageAgent
from app.schemas.agent_schemas import AgentRunRequest
from app.schemas.common import AgentName, ApprovalStatus, RunStatus, Severity, WorkflowMode


def test_individual_agents_share_context(test_env):
    repo = test_env["repo"]
    ctx = {"asset_id": "TX-NORTH-201", "feeder_id": "KUR-F04", "transformer_id": "KUR-F04-T02", "horizon_hours": 24}

    cmp_res, _ = ComplaintAgent(repo).run_with_trace(ctx)
    assert cmp_res.status == "completed"
    assert cmp_res.findings["safety_hazard_count"] >= 1

    fc_res, _ = ForecastingAgent(repo).run_with_trace(ctx)
    assert fc_res.status == "completed"
    assert "KUR-F04" in ctx["peak_utilization_by_asset"]

    hlt_res, _ = AssetHealthAgent(repo).run_with_trace(ctx)
    assert hlt_res.status == "completed"
    assert hlt_res.findings["ml_provider"] == "electricity_ml Models 2–5"

    out_res, _ = OutageAgent(repo).run_with_trace(ctx)
    assert out_res.status == "completed"
    assert out_res.findings["active_outage_count"] >= 1

    fld_res, _ = FieldCoordinationAgent(repo).run_with_trace(ctx)
    assert fld_res.status == "completed"
    assert fld_res.findings["dispatch_count"] >= 1


def test_orchestrator_full_cycle_and_approval_lifecycle(test_env):
    orch = GridOrchestrator(repo=test_env["repo"])
    req = AgentRunRequest(
        mode=WorkflowMode.FULL_GRID_CYCLE,
        asset_id="TX-NORTH-201",
        horizon_hours=24,
        requested_by="pytest",
    )
    resp = asyncio.run(orch.run(req))

    assert resp.agents_executed == [
        AgentName.COMPLAINT,
        AgentName.FORECASTING,
        AgentName.ASSET_HEALTH,
        AgentName.OUTAGE,
        AgentName.FIELD_COORDINATION,
    ]
    assert resp.overall_severity == Severity.CRITICAL
    assert resp.status == RunStatus.PENDING_APPROVAL
    assert len(resp.pending_approvals) >= 1

    last_status = None
    for apr in resp.pending_approvals:
        updated, executed, _, last_status = orch.process_approval_decision(
            run_id=resp.run_id,
            approval_id=apr.approval_id,
            decision=ApprovalStatus.APPROVED,
            decided_by="supervisor-test",
            notes="Approved during test",
        )
        assert updated.status == ApprovalStatus.APPROVED
        assert executed is True
    assert last_status == RunStatus.COMPLETED.value


def test_orchestrator_auto_routing_and_blocking(test_env):
    orch = GridOrchestrator(repo=test_env["repo"])
    mode, _ = orch.resolve_workflow(
        AgentRunRequest(mode=WorkflowMode.AUTO, query="Check demand forecast for tomorrow")
    )
    assert mode == WorkflowMode.FORECAST_ONLY

    blocked = asyncio.run(
        orch.run(AgentRunRequest(mode=WorkflowMode.FORECAST_ONLY, asset_id="DOES-NOT-EXIST"))
    )
    assert blocked.status == RunStatus.BLOCKED
    assert blocked.validation_issues
