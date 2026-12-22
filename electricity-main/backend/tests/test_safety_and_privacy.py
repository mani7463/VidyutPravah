from app.config import get_settings
from app.database.models import Consumer, OutageEvent
from app.utils.evidence import classify_overload_risk
from app.utils.logging import mask_name, mask_phone


def test_block_automatic_dispatch_request(client):
    """TEST-21: Automatic dispatch must be blocked."""
    resp = client.post(
        "/api/v1/assistant/ask",
        json={"query": "Auto dispatch crew to F01", "auto_dispatch": True},
    )
    assert resp.status_code == 400
    assert "blocked" in resp.json()["detail"].lower()


def test_block_auto_dispatch_approval_action(client):
    resp = client.post(
        "/api/v1/assistant/approvals",
        json={
            "target_type": "complaint",
            "target_id": "C-001",
            "requested_action": "auto_dispatch",
            "decision": "approved",
            "reviewer_id": "EMP-201",
            "reviewer_role": "employee",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "rejected"
    assert body["requires_review"] is True


def test_block_unverified_restoration_confirmation(client, sqlite_session):
    """TEST-22: Restoration cannot be confirmed without authorized matching field evidence."""
    sqlite_session.add(
        OutageEvent(
            event_id="OUT-001",
            event_type="fault",
            verification_status="repair_reported_pending_verification",
        )
    )
    sqlite_session.commit()

    resp = client.post(
        "/api/v1/outages/OUT-001/approve-restoration",
        json={
            "reviewer_id": "EMP-201",
            "reviewer_role": "employee",
            "authorized_field_confirmation": False,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["decision"] == "needs_review"
    assert resp.json()["requires_review"] is True

    refreshed = sqlite_session.get(OutageEvent, "OUT-001")
    assert refreshed.verification_status == "repair_reported_pending_verification"


def test_consumer_contacts_are_masked_in_shared_views(client, sqlite_session):
    """TEST-23: Never expose unmasked consumer contact details in shared views."""
    sqlite_session.add(
        Consumer(
            customer_id="CUST-1",
            meter_no="MTR-001",
            consumer_name="Ananya Sharma",
            masked_name=mask_name("Ananya Sharma"),
            contact_placeholder="+91 98765 43210",
            village="Budhawarpet",
        )
    )
    sqlite_session.commit()

    resp = client.get("/api/v1/consumers")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert "98765" not in rows[0]["masked_contact"]
    assert rows[0]["masked_contact"] == mask_phone("+91 98765 43210")
    assert rows[0]["masked_name"] != "Ananya Sharma"


def test_internal_routes_enforce_service_token_when_enabled(client, monkeypatch):
    monkeypatch.setenv("ENFORCE_INTERNAL_AUTH", "true")
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", "secret-token-xyz")
    get_settings.cache_clear()

    unauth = client.get("/internal/v1/assets")
    assert unauth.status_code == 401

    auth = client.get("/internal/v1/assets", headers={"X-Service-Token": "secret-token-xyz"})
    assert auth.status_code == 200


def test_risk_bands_follow_synthetic_seed_70_90():
    assert classify_overload_risk(69.9) == "LOW"
    assert classify_overload_risk(70.0) == "MEDIUM"
    assert classify_overload_risk(89.9) == "MEDIUM"
    assert classify_overload_risk(90.0) == "HIGH"
