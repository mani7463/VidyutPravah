"""PS03 Kurnool integration tests verifying `electricity_ml`, scoped agents, and all 25 evaluations."""

from __future__ import annotations

from app.agents.ps03_agents import (
    ComplaintFieldCoordinationAgent,
    DemandNetworkRiskAgent,
)
from app.agents.ps03_evaluations import run_all_25_evaluations
from app.guards.approval import ApprovalGuard
from app.schemas.common import ActionType, AgentName, Severity
from app.schemas.domain_schemas import ProposedAction


def test_all_25_ps03_evaluations_pass(test_env):
    report = run_all_25_evaluations(db_path=test_env["db_path"], write_csv=True)
    assert report["ml_provider"] == "electricity_ml (Models 1–5)"
    assert report["total"] == 25
    assert report["passed"] == 25, f"Failures: {[r for r in report['results'] if r['result'] != 'PASS']}"


def test_scoped_agent_least_privilege_and_always_approve_dispatch(test_env):
    db_path = test_env["db_path"]

    net = DemandNetworkRiskAgent(db_path=db_path).run(feeder_id="KUR-F04", horizon_hours=24)
    assert net["pii_accessible"] is False
    assert net["ml_provider"] == "electricity_ml.agent_tools (Models 1–5)"
    assert net["remote_switching_blocked"] is True
    assert "SIMULATED DEMONSTRATION" in net["disclaimer"]
    assert net["resolved_evidence_sample"]

    cmp_out = ComplaintFieldCoordinationAgent(db_path=db_path).run(feeder_id="KUR-F04")
    assert cmp_out["can_switch_equipment"] is False
    assert cmp_out["auto_dispatch_blocked"] is True
    assert cmp_out["pii_masked"] is True
    assert cmp_out["draft_consumer_update"]["auto_send"] is False
    assert cmp_out["draft_consumer_update"]["telugu_draft"]

    req = ApprovalGuard(test_env["repo"]).evaluate_action(
        ProposedAction(
            action_id="DSP-HI",
            action_type=ActionType.CREW_DISPATCH,
            source_agent=AgentName.FIELD_COORDINATION,
            title="High confidence dispatch",
            description="Must stay gated",
            confidence=0.99,
            severity=Severity.HIGH,
        ),
        [],
    )
    assert req.requires_approval is True
    assert req.policy_rule == "PS03_SUPERVISOR_DISPATCH_POLICY"


def test_ps03_api_and_ml_passthrough_endpoints(client):
    # Direct electricity_ml pass-through routes
    assert client.get("/api/v1/ml/feeder-forecast").json()["forecast_count"] == 8
    assert client.get("/api/v1/ml/transformer-forecast").json()["forecast_count"] == 24
    assert len(client.get("/api/v1/ml/overload-alerts").json()["alerts"]) == 24
    assert client.get("/api/v1/ml/anomalies?limit=10").json()["returned_count"] == 10
    assert len(client.get("/api/v1/ml/outage-risks").json()["assessments"]) == 24
    assert client.get("/api/v1/ml/evidence/EV-TRF-KUR-F05-T03").json()["evidence"]["source_table"] == "Transformers.csv"
    assert client.get("/api/v1/ml/model-performance").status_code == 200

    # Kurnool + PS03 agent routes
    assert client.get("/api/v1/kurnool/summary").json()["counts"]["feeders"] == 8
    assert len(client.get("/api/v1/kurnool/feeders").json()) == 8
    assert len(client.get("/api/v1/kurnool/transformers").json()) == 24

    consumers = client.get("/api/v1/kurnool/consumers/search?q=CUST-0001").json()
    assert consumers and "phone_number" not in consumers[0] and "*" in consumers[0]["masked_phone"]

    fc30 = client.post("/api/v1/kurnool/forecast/feeder", json={"feeder_id": "KUR-F01", "horizon_hours": 720})
    assert fc30.status_code == 200 and len(fc30.json()["daily_summary"]) >= 30

    coord = client.post("/api/v1/ps03/coordinate", json={"feeder_id": "KUR-F04", "horizon_hours": 24})
    assert coord.status_code == 200 and coord.json()["staff_approval_required"] is True

    wi = client.post(
        "/api/v1/what-if",
        json={
            "feeder_id": "KUR-F04",
            "demand_delta_pct": 25,
            "temperature_delta_c": 4,
            "planned_shutdown_transformer_ids": ["KUR-F04-T01"],
        },
    )
    assert wi.status_code == 200 and wi.json()["remote_switching_blocked"] is True

    f12 = client.post("/api/v1/scenarios/f12/analyze")
    assert f12.status_code == 200 and f12.json()["risk_level"] == "HIGH"
    assert f12.json()["restoration_confirmed"] is False

    ev = client.get("/api/v1/evaluations/run")
    assert ev.status_code == 200 and ev.json()["passed"] == 25
