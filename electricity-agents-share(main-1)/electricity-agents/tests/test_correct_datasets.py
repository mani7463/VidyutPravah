"""Integration tests for models and agents running on `data/correct_datasets/`."""

from __future__ import annotations

from app.ml.correct_provider import (
    analyze_correct_f12,
    cluster_correct_complaints,
    get_correct_models_status,
    list_correct_employees_masked,
    predict_correct_feeder,
    predict_correct_transformer,
    search_correct_consumers_masked,
)


def test_correct_models_trained_and_beat_baselines():
    st = get_correct_models_status()
    assert st["trained"] is True
    m = st["models"]
    assert set(m.keys()) == {
        "correct_feeder_demand",
        "correct_transformer_demand",
        "correct_asset_anomaly",
    }
    assert m["correct_feeder_demand"]["beats_baseline_mae"] is True
    assert m["correct_transformer_demand"]["test_metrics"]["mae"] < m["correct_transformer_demand"]["baseline_7d_test_metrics"]["mae"]
    assert m["correct_transformer_demand"]["overload_classifier_test_metrics"]["roc_auc"] > 0.90


def test_correct_privacy_zero_password_or_raw_pii_leak():
    cons = search_correct_consumers_masked(limit=400)
    assert len(cons) == 400
    assert all("password" not in c and "mobile_number" not in c and "name" not in c and "*" in c["masked_mobile"] for c in cons)

    emps = list_correct_employees_masked()
    assert len(emps) == 32
    assert all("password" not in e and "phone" not in e and "name" not in e and "*" in e["masked_phone"] for e in emps)


def test_correct_all_feeders_txs_clustering_f12_and_api(client):
    assert client.get("/api/v1/correct/summary").status_code == 200
    assert client.get("/api/v1/correct/models").json()["trained"] is True
    assert len(client.get("/api/v1/correct/consumers/search?limit=50").json()) == 50
    assert len(client.get("/api/v1/correct/employees?available_only=true").json()) == 24

    for i in range(1, 13):
        fid = f"KUR-F{i:02d}"
        fc = predict_correct_feeder(fid, horizon_hours=24)
        assert len(fc["hourly_points"]) == 24
        assert all(p["lower_bound_kva"] <= p["predicted_load_kva"] <= p["upper_bound_kva"] for p in fc["hourly_points"])

    for i in range(1, 17):
        tid = f"KUR-DT-{i:02d}"
        tx = predict_correct_transformer(tid, horizon_days=7)
        assert len(tx["daily_points"]) == 7 and tx["risk_level"] in {"LOW", "MEDIUM", "HIGH"}

    cl = cluster_correct_complaints()
    assert cl["total_complaints_analyzed"] == 192

    f12 = analyze_correct_f12()
    assert f12["complaints_count"] == 26
    assert f12["risk_level"] == "HIGH"
    assert f12["restoration_confirmed"] is False
    assert f12["maintenance_coverage_checks"]["village_a"]["covers_target"] is True
    assert f12["maintenance_coverage_checks"]["village_b"]["covers_target"] is False
    assert f12["stale_field_note_check"]["flagged"] is True
    assert len(f12["clustering"]["prevented_false_merges"]) >= 1

    om = client.post("/api/v1/correct/overload-mitigation", json={"feeder_id": "KUR-F01", "horizon_hours": 24})
    assert om.status_code == 200 and om.json()["physical_actions_blocked"] is True
    assert client.post("/api/v1/correct/forecast/feeder", json={"feeder_id": "BAD"}).status_code == 404
    assert client.post("/api/v1/correct/forecast/transformer", json={"transformer_id": "BAD"}).status_code == 404
    assert client.post("/api/v1/correct/complaints/cluster").status_code == 200
    assert client.post("/api/v1/correct/scenarios/f12").status_code == 200
    assert client.post("/api/v1/correct/meter-health", json={}).status_code == 200
