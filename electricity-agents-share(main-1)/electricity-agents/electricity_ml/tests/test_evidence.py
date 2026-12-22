"""Unit tests for Evidence Intelligence traceability and API endpoints."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.app import app
from src.data_preprocessing import get_project_paths
from src.evidence_engine import (
    REQUIRED_ALERT_FIELDS,
    VALID_CLASSIFICATIONS,
    normalize_verification_status,
)


def test_mock_verified_never_escalated_to_real_verified():
    assert normalize_verification_status("MOCK VERIFIED") == "SIMULATED"
    assert normalize_verification_status("SYNTHETIC") == "SIMULATED"
    assert normalize_verification_status("Inspection requested / unverified") == "UNVERIFIED"
    assert normalize_verification_status("MODEL INFERENCE") == "MODEL INFERENCE"


def test_all_generated_alerts_have_required_traceable_fields():
    paths = get_project_paths(ROOT)
    reg = json.loads((paths["evidence_reports"] / "evidence_registry.json").read_text(encoding="utf-8"))
    records = reg["records"]

    for fname, list_key in [
        ("overload_alerts.json", "alerts"),
        ("anomalies_feeders.json", "anomalies"),
        ("anomalies_transformers.json", "anomalies"),
        ("outage_risks.json", "assessments"),
    ]:
        data = json.loads((paths["alerts"] / fname).read_text(encoding="utf-8"))
        items = data[list_key]
        assert len(items) > 0, f"{fname} should contain records"
        for item in items:
            for field in REQUIRED_ALERT_FIELDS:
                assert field in item, f"Missing '{field}' in {fname} item {item.get('alert_id')}"
            assert item["verification_status"] in VALID_CLASSIFICATIONS
            assert len(item["supporting_evidence_ids"]) >= 1
            for ev_id in item["supporting_evidence_ids"]:
                assert ev_id in records, f"Dangling evidence ID '{ev_id}' referenced by {item['alert_id']}"


def test_fastapi_endpoints_return_structured_json():
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_ff = client.get("/api/feeder-forecast")
    assert r_ff.status_code == 200
    assert r_ff.json()["forecast_count"] == 8

    r_tf = client.get("/api/transformer-forecast")
    assert r_tf.status_code == 200
    assert r_tf.json()["forecast_count"] == 24

    r_ovl = client.get("/api/overload-alerts")
    assert r_ovl.status_code == 200
    ovl_alerts = r_ovl.json()["alerts"]
    assert len(ovl_alerts) == 24

    # Trace an actual evidence ID from the first overload alert
    first_ev_id = ovl_alerts[0]["supporting_evidence_ids"][0]
    r_ev = client.get(f"/api/evidence/{first_ev_id}")
    assert r_ev.status_code == 200
    assert r_ev.json()["evidence"]["evidence_id"] == first_ev_id

    # Missing evidence ID returns clean 404
    r_missing = client.get("/api/evidence/EV-DOES-NOT-EXIST")
    assert r_missing.status_code == 404

    r_anm = client.get("/api/anomalies?limit=10")
    assert r_anm.status_code == 200
    assert r_anm.json()["returned_count"] == 10

    r_out = client.get("/api/outage-risks")
    assert r_out.status_code == 200
    assert len(r_out.json()["assessments"]) == 24

    r_perf = client.get("/api/model-performance")
    assert r_perf.status_code == 200
    assert "models" in r_perf.json()
