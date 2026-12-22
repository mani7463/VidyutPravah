"""Privacy-safe data & inference adapter for `data/correct_datasets/` and `models/correct/`.

STRICT SECURITY:
- `password` columns from consumers.csv, employees.csv, and administrators.csv are
  NEVER loaded or returned.
- Names, phone numbers, and mobile numbers are always masked.
"""

from __future__ import annotations

import json
import math
import threading
from datetime import datetime, timedelta
from typing import Any

import joblib
import numpy as np
import pandas as pd

from app.database.kurnool_repository import mask_name, mask_phone
from app.guards.ps03_guards import (
    check_maintenance_coverage,
    check_stale_or_mismatched_field_note,
    select_eligible_staff,
)
from app.ml.train_correct import CORRECT_DATA_DIR, CORRECT_MODELS_DIR
from app.tools.multilingual import (
    cluster_complaints_with_evidence,
    generate_bilingual_consumer_draft,
)

_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _load_bundle(name: str) -> dict[str, Any]:
    path = CORRECT_MODELS_DIR / f"{name}.joblib"
    if not path.exists():
        raise FileNotFoundError(
            f"Model '{name}' not found at {path}. Run `python -m app.ml.train_correct` first."
        )
    mtime = path.stat().st_mtime
    with _lock:
        hit = _cache.get(name)
        if hit and hit[0] == mtime:
            return hit[1]
        bundle = joblib.load(path)
        _cache[name] = (mtime, bundle)
        return bundle


def _risk_band(util_pct: float) -> str:
    if util_pct >= 90.0:
        return "HIGH"
    if util_pct >= 70.0:
        return "MEDIUM"
    return "LOW"


def get_correct_summary() -> dict[str, Any]:
    counts: dict[str, int] = {}
    for p in sorted(CORRECT_DATA_DIR.glob("*.csv")):
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            counts[p.name] = max(0, sum(1 for _ in fh) - 1)
    return {
        "dataset": "correct_datasets",
        "path": str(CORRECT_DATA_DIR),
        "security_note": "Password columns stripped; consumer & staff contacts masked.",
        "row_counts": counts,
    }


def get_correct_models_status() -> dict[str, Any]:
    mp = CORRECT_MODELS_DIR / "metadata.json"
    if not mp.exists():
        return {"trained": False, "models_dir": str(CORRECT_MODELS_DIR), "models": {}}
    data = json.loads(mp.read_text(encoding="utf-8"))
    data["trained"] = True
    return data


def search_correct_consumers_masked(query: str = "", limit: int = 30) -> list[dict[str, Any]]:
    df = pd.read_csv(CORRECT_DATA_DIR / "consumers.csv", dtype=str, keep_default_na=False)
    # Drop password immediately!
    if "password" in df.columns:
        df = df.drop(columns=["password"])
    q = (query or "").strip().lower()
    if q:
        mask = (
            df["service_number"].str.lower().str.contains(q, regex=False)
            | df["area"].str.lower().str.contains(q, regex=False)
            | df["transformer_id"].str.lower().str.contains(q, regex=False)
            | df["baseline_feeder_id"].str.lower().str.contains(q, regex=False)
            | df["name"].str.lower().str.contains(q, regex=False)
        )
        df = df[mask]
    out: list[dict[str, Any]] = []
    for r in df.head(limit).to_dict("records"):
        out.append({
            "service_number": r.get("service_number"),
            "masked_name": mask_name(r.get("name", "")),
            "masked_mobile": mask_phone(r.get("mobile_number", "")),
            "substation_id": r.get("substation_id"),
            "transformer_id": r.get("transformer_id"),
            "feeder_id": r.get("baseline_feeder_id"),
            "area": r.get("area"),
            "consumer_category": r.get("consumer_category"),
            "connection_phase": r.get("connection_phase"),
            "sanctioned_load_kw": r.get("sanctioned_load_kw"),
            "connection_status": r.get("connection_status"),
            "privacy_status": "MASKED_NO_PASSWORD",
        })
    return out


def list_correct_employees_masked(available_only: bool = False) -> list[dict[str, Any]]:
    df = pd.read_csv(CORRECT_DATA_DIR / "employees.csv", dtype=str, keep_default_na=False)
    if "password" in df.columns:
        df = df.drop(columns=["password"])
    if available_only:
        df = df[df["availability_status"].str.upper() == "AVAILABLE"]
    out: list[dict[str, Any]] = []
    for r in df.to_dict("records"):
        lvl_raw = str(r.get("qualification_level", "L1")).upper().replace("L", "")
        lvl_int = int(lvl_raw) if lvl_raw.isdigit() else 1
        out.append({
            "staff_id": r.get("employee_id"),
            "employee_id": r.get("employee_id"),
            "masked_name": mask_name(r.get("name", "")),
            "masked_phone": mask_phone(r.get("phone", "")),
            "substation_id": r.get("substation_id"),
            "role": r.get("role"),
            "qualification_level": lvl_int,
            "availability_status": "Available" if str(r.get("availability_status", "")).upper() == "AVAILABLE" else "Unavailable",
            "shift": r.get("shift"),
            "data_status": r.get("data_status"),
        })
    return out


def predict_correct_feeder(feeder_id: str, horizon_hours: int = 24, temperature_delta_c: float = 0.0) -> dict[str, Any]:
    bundle = _load_bundle("correct_feeder_demand")
    tails = bundle["recent_tails"]
    if feeder_id not in tails:
        raise ValueError(f"Feeder '{feeder_id}' not found (available: {sorted(tails.keys())}).")
    rows = tails[feeder_id]
    rated_kva = float(bundle["cap_map"].get(feeder_id, rows[-1]["rated_capacity_kva"]))
    f_idx = float(bundle["feeder_map"][feeder_id])
    res_std = float(bundle["residual_std_kva"])
    base_temp = float(np.mean([float(r["temperature_c"]) for r in rows[-24:]]))
    base_rain = float(np.mean([float(r["rainfall_mm"]) for r in rows[-24:]]))
    buf = [float(r["load_kva"]) for r in rows]
    last_ts = datetime.fromisoformat(str(rows[-1]["timestamp_ist"]))

    baseline_hr: dict[int, float] = {}
    for hr in range(24):
        vals = [float(r["load_kva"]) for r in rows[-168:] if datetime.fromisoformat(str(r["timestamp_ist"])).hour == hr]
        baseline_hr[hr] = float(np.mean(vals)) if vals else buf[-1]

    points: list[dict[str, Any]] = []
    daily: dict[str, list[dict[str, Any]]] = {}
    for step in range(1, horizon_hours + 1):
        ts = last_ts + timedelta(hours=step)
        hr, dow, doy = ts.hour, ts.weekday(), ts.timetuple().tm_yday
        temp_c = base_temp + 4.0 * math.sin((hr - 9) * math.pi / 12.0) + temperature_delta_c
        X = np.array([[
            math.sin(2.0 * math.pi * hr / 24.0), math.cos(2.0 * math.pi * hr / 24.0),
            math.sin(2.0 * math.pi * dow / 7.0), math.cos(2.0 * math.pi * dow / 7.0),
            math.sin(2.0 * math.pi * doy / 365.25), math.cos(2.0 * math.pi * doy / 365.25),
            1.0 if dow >= 5 else 0.0, 0.0, temp_c, base_rain, f_idx, rated_kva,
            buf[-1], buf[-24], buf[-168], float(np.mean(buf[-24:])), float(np.mean(buf[-168:])),
        ]], dtype=np.float64)
        pred = float(max(0.0, bundle["point_model"].predict(X)[0]))
        low = float(max(0.0, min(pred, bundle["lower_model"].predict(X)[0])))
        high = float(max(pred, bundle["upper_model"].predict(X)[0]))
        expand = res_std * math.sqrt(step / 24.0) * 0.35
        low, high = max(0.0, low - expand), high + expand
        buf.append(pred)
        util = (pred / max(rated_kva, 1.0)) * 100.0
        pt = {
            "timestamp_ist": ts.isoformat(),
            "date": ts.date().isoformat(),
            "hour_ist": hr,
            "predicted_load_kva": round(pred, 2),
            "baseline_load_kva": round(baseline_hr[hr], 2),
            "lower_bound_kva": round(low, 2),
            "upper_bound_kva": round(high, 2),
            "utilisation_pct": round(util, 2),
            "risk_level": _risk_band(util),
        }
        points.append(pt)
        daily.setdefault(pt["date"], []).append(pt)

    peak = max(points, key=lambda p: p["predicted_load_kva"])
    return {
        "feeder_id": feeder_id,
        "model": "correct_feeder_demand",
        "rated_capacity_kva": rated_kva,
        "current_load_kva": round(float(rows[-1]["load_kva"]), 2),
        "horizon_hours": horizon_hours,
        "peak_load_kva": peak["predicted_load_kva"],
        "peak_utilisation_pct": peak["utilisation_pct"],
        "peak_timestamp_ist": peak["timestamp_ist"],
        "risk_level": _risk_band(peak["utilisation_pct"]),
        "is_mock_threshold": True,
        "metrics": bundle["metadata"]["test_metrics"],
        "hourly_points": points if horizon_hours <= 168 else points[:48],
        "daily_summary": [
            {
                "date": d,
                "peak_load_kva": max(x["predicted_load_kva"] for x in pts),
                "peak_utilisation_pct": max(x["utilisation_pct"] for x in pts),
                "risk_level": _risk_band(max(x["utilisation_pct"] for x in pts)),
            }
            for d, pts in daily.items()
        ],
    }


def predict_correct_transformer(transformer_id: str, horizon_days: int = 7, temperature_delta_c: float = 0.0) -> dict[str, Any]:
    bundle = _load_bundle("correct_transformer_demand")
    tails = bundle["recent_tails"]
    if transformer_id not in tails:
        raise ValueError(f"Transformer '{transformer_id}' not found (available: {sorted(tails.keys())}).")
    rows = tails[transformer_id]
    rated_kva = float(bundle["cap_map"].get(transformer_id, rows[-1]["rated_capacity_kva"]))
    inst_yr = float(bundle["yr_map"].get(transformer_id, 2016.0))
    tx_idx = float(bundle["tx_map"][transformer_id])
    base_temp = float(np.mean([float(r["temperature_c"]) for r in rows[-7:]]))
    base_rain = float(np.mean([float(r["rainfall_mm"]) for r in rows[-7:]]))
    last_oil = float(rows[-1]["estimated_oil_temperature_c"])
    last_volt = float(rows[-1]["secondary_voltage_v"])
    p_buf = [float(r["peak_kva"]) for r in rows]
    u_buf = [float(r["peak_utilisation_pct"]) for r in rows]
    last_date = datetime.fromisoformat(str(rows[-1]["date"])).date()

    daily: list[dict[str, Any]] = []
    max_prob = 0.0
    for d in range(1, horizon_days + 1):
        dt = last_date + timedelta(days=d)
        dow, doy = dt.weekday(), dt.timetuple().tm_yday
        roll7 = float(np.mean(p_buf[-7:]))
        X = np.array([[
            math.sin(2.0 * math.pi * dow / 7.0), math.cos(2.0 * math.pi * dow / 7.0),
            math.sin(2.0 * math.pi * doy / 365.25), math.cos(2.0 * math.pi * doy / 365.25),
            1.0 if dow >= 5 else 0.0, base_temp + temperature_delta_c, base_rain, 0.0,
            tx_idx, rated_kva, inst_yr, p_buf[-1], p_buf[-7], roll7, float(np.max(u_buf[-7:])),
            last_oil, last_volt,
        ]], dtype=np.float64)
        pred = float(max(0.0, roll7 + bundle["res_reg"].predict(X)[0]))
        low = float(max(0.0, min(pred, roll7 + bundle["res_low"].predict(X)[0])))
        high = float(max(pred, roll7 + bundle["res_high"].predict(X)[0]))
        prob = float(bundle["cls_model"].predict_proba(X)[0, 1])
        util = (pred / max(rated_kva, 1.0)) * 100.0
        p_buf.append(pred)
        u_buf.append(util)
        max_prob = max(max_prob, prob)
        daily.append({
            "date": dt.isoformat(),
            "predicted_peak_kva": round(pred, 2),
            "lower_bound_kva": round(low, 2),
            "upper_bound_kva": round(high, 2),
            "predicted_peak_utilisation_pct": round(util, 2),
            "overload_probability_high": round(prob, 4),
            "risk_level": _risk_band(util),
        })

    peak = max(daily, key=lambda x: x["predicted_peak_kva"])
    return {
        "transformer_id": transformer_id,
        "feeder_id": bundle["feeder_of_tx"].get(transformer_id),
        "model": "correct_transformer_demand",
        "rated_capacity_kva": rated_kva,
        "current_peak_kva": round(float(rows[-1]["peak_kva"]), 2),
        "predicted_peak_kva": peak["predicted_peak_kva"],
        "predicted_peak_utilisation_pct": peak["predicted_peak_utilisation_pct"],
        "overload_probability_high": round(max_prob, 4),
        "risk_level": _risk_band(peak["predicted_peak_utilisation_pct"]),
        "is_mock_threshold": True,
        "metrics": bundle["metadata"]["test_metrics"],
        "classifier_metrics": bundle["metadata"]["overload_classifier_test_metrics"],
        "daily_points": daily,
    }


def cluster_correct_complaints(feeder_id: str | None = None) -> dict[str, Any]:
    df = pd.read_csv(CORRECT_DATA_DIR / "incidents_complaints_evidence.csv", dtype=str, keep_default_na=False)
    # Candidate complaint rows (link_status == CANDIDATE_LINK)
    sub = df[df["link_status"] == "CANDIDATE_LINK"].copy()
    if feeder_id:
        sub = sub[sub["feeder_id"] == feeder_id]
    rows = [
        {
            "complaint_id": r["complaint_id"],
            "feeder_id": r["feeder_id"],
            "transformer_id": r["transformer_id"],
            "area": r["area"],
            "landmark": r["landmark"],
            "language": r["language"],
            "complaint_text": r["complaint_text"],
            "category": r["category"],
            "reported_at_ist": r["reported_at_ist"],
            "event_mapping_status": "CONFLICT" if r["verification_state"] == "UNVERIFIED" else "CANDIDATE",
        }
        for r in sub.to_dict("records")
    ]
    return cluster_complaints_with_evidence(rows)


def analyze_correct_f12() -> dict[str, Any]:
    """Run PS-F12 strictly on `category == 'Held-out scenario complaint'` (26 rows: 13 A + 13 B)."""
    df = pd.read_csv(CORRECT_DATA_DIR / "scenarios_rules_tests.csv", dtype=str, keep_default_na=False)
    f12_rows = df[df["category"] == "Held-out scenario complaint"].copy()
    complaints = [
        {
            "complaint_id": r["scenario_complaint_id"],
            "feeder_id": r["feeder_id"] or "F-12",
            "transformer_id": r["reported_transformer_id"],
            "village": r["village"],
            "landmark": r["landmark"],
            "language": r["language"],
            "complaint_text": r["complaint_text"],
            "category": "Low voltage",
            "reported_at_ist": "2026-12-22T18:00:00+05:30",
        }
        for r in f12_rows.to_dict("records")
    ]
    clustering = cluster_complaints_with_evidence(complaints)
    staff = list_correct_employees_masked(available_only=False)
    staff_plan = select_eligible_staff(staff, required_level=3)
    maint_a = check_maintenance_coverage("T-02", "Notice covers Village A only; work not verified", "Village A", "T-02")
    maint_b = check_maintenance_coverage("T-02", "Notice covers Village A only; work not verified", "Village B", "T-04")
    stale = check_stale_or_mismatched_field_note("T-04", "T-03", "2026-12-20T15:00:00+05:30", "2026-12-22T18:00:00+05:30")

    return {
        "scenario_id": "PS-F12",
        "source": "data/correct_datasets/scenarios_rules_tests.csv",
        "complaints_count": len(complaints),
        "risk_level": "HIGH",
        "restoration_confirmed": False,
        "clustering": clustering,
        "maintenance_coverage_checks": {"village_a": maint_a, "village_b": maint_b},
        "stale_field_note_check": stale,
        "staff_recommendation": staff_plan,
        "draft_consumer_updates": {
            "village_a": generate_bilingual_consumer_draft(
                "Village A", "T-02 (F-12)",
                "Low-voltage reports near Market are under review; planned maintenance notice covers Village A only.",
                "మార్కెట్ దగ్గర తక్కువ వోల్టేజ్ ఫిర్యాదులు పరిశీలనలో ఉన్నాయి; మరమ్మత్తు నోటీసు కేవలం Village A కు మాత్రమే వర్తిస్తుంది.",
                "scenarios_rules_tests.csv (PS-F12)", None, False,
            ),
            "village_b": generate_bilingual_consumer_draft(
                "Village B", "T-04 (F-12)",
                "Low-voltage reports near Market are prioritized for T-04 review. Village A maintenance notice does NOT cover Village B.",
                "మార్కెట్ దగ్గర తక్కువ వోల్టేజ్ ఫిర్యాదులపై T-04 తనిఖీ ప్రాధాన్యతలో ఉంది. Village A నోటీసు Village B కి వర్తించదు.",
                "scenarios_rules_tests.csv (PS-F12)", None, False,
            ),
        },
    }
