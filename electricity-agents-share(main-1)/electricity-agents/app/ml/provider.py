"""Official ML provider wrapping the provided `electricity_ml` package (untouched).

Every prediction, overload risk, anomaly, outage risk, and evidence lookup comes
directly from `electricity_ml.agent_tools` (Models 1–5 + evidence_registry.json).
Mandatory guardrails from electricity_ml/AGENT_INTEGRATION_GUIDE.md are preserved:
- Outputs carry SIMULATED DEMONSTRATION / MODEL INFERENCE disclaimers.
- Model 4 anomalies are statistical outliers, NOT proof of failure or theft.
- Model 5 provides qualitative evidence-based outage risk (NO fabricated probabilities).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from app.config import PROJECT_ROOT
from electricity_ml.agent_tools import (
    get_anomalies,
    get_evidence,
    get_feeder_forecast,
    get_model_performance,
    get_outage_risks,
    get_overload_alerts,
    get_transformer_forecast,
)

ELECTRICITY_ML_DIR = PROJECT_ROOT / "electricity_ml"
ELECTRICITY_ML_MODELS_DIR = ELECTRICITY_ML_DIR / "models"
SIMULATED_DISCLAIMER = (
    "SIMULATED DEMONSTRATION: Outputs come from the provided electricity_ml package "
    "trained on synthetic Kurnool prototype data (cutoff 2026-12-22 IST) and are "
    "MODEL INFERENCE — NOT verified utility measurements or switching instructions."
)


def classify_pol01_risk(utilisation_pct: float) -> str:
    """POL01 thresholds: LOW <70%, MEDIUM 70-<90%, HIGH >=90%."""
    if utilisation_pct >= 90.0:
        return "HIGH"
    if utilisation_pct >= 70.0:
        return "MEDIUM"
    return "LOW"


def get_official_model_statuses() -> dict[str, Any]:
    """Return status & metrics of all 5 models inside electricity_ml/models/."""
    meta = get_model_performance()
    models_dict = meta.get("models", {})
    model_files = {
        "model_1_feeder_demand_forecasting": "feeder_demand_model.joblib",
        "model_2_transformer_demand_forecasting": "transformer_demand_model.joblib",
        "model_3_overload_intelligence": None,  # rule-based engine using Model 2 output
        "model_4_anomaly_detection": "feeder_anomaly_model.joblib",
        "model_5_outage_risk_intelligence": None,  # qualitative evidence-based engine
    }
    infos: list[dict[str, Any]] = []
    for key, payload in models_dict.items():
        fname = model_files.get(key)
        fpath = str(ELECTRICITY_ML_MODELS_DIR / fname) if fname else str(ELECTRICITY_ML_DIR / "outputs")
        exists = (ELECTRICITY_ML_MODELS_DIR / fname).exists() if fname else (ELECTRICITY_ML_DIR / "outputs").exists()
        infos.append({
            "model_name": key,
            "display_name": payload.get("model_name", key),
            "version": payload.get("model_version", "1.0.0"),
            "loaded": exists,
            "artifact_path": fpath,
            "dataset": payload.get("dataset", "Kurnool CSV tables"),
            "metrics": payload.get("metrics", {}),
        })

    return {
        "provider": "electricity_ml (provided package)",
        "models_dir": str(ELECTRICITY_ML_MODELS_DIR),
        "all_loaded": all(m["loaded"] for m in infos) and len(infos) == 5,
        "disclaimer": meta.get("disclaimer", SIMULATED_DISCLAIMER),
        "evidence_registry_count": meta.get("evidence_registry", {}).get("total_indexed_records", 0),
        "models": infos,
        "raw_metadata": meta,
    }


def resolve_evidence_ids(evidence_ids: list[str], limit: int = 5) -> list[dict[str, Any]]:
    """Resolve supporting_evidence_ids through electricity_ml's evidence_registry.json."""
    resolved: list[dict[str, Any]] = []
    for eid in evidence_ids[:limit]:
        try:
            res = get_evidence(eid)
            resolved.append(res["evidence"])
        except KeyError:
            resolved.append({"evidence_id": eid, "status": "NOT_FOUND_IN_REGISTRY"})
    return resolved


def build_feeder_horizon_forecast(
    feeder_id: str,
    feeder_meta: dict[str, Any],
    history_rows: list[dict[str, Any]],
    horizon_hours: int = 24,
    temperature_delta_c: float = 0.0,
    demand_multiplier: float = 1.0,
    holiday_event_flag: bool = False,
    capacity_override_kva: float | None = None,
) -> dict[str, Any]:
    """Build 24h / 7d (168h) / 30d (720h) view anchored on electricity_ml Model 1 output.

    - For the next hour (step 1), uses the exact Model 1 `FeederDemandRandomForest` prediction
      and uncertainty interval (`approx_interval_low_kva`, `approx_interval_high_kva`).
    - For steps > 1, projects diurnal variation from the feeder's actual trailing 7-day
      hourly profile anchored to Model 1's prediction & ensemble std — clearly labeled
      MODEL INFERENCE / PROJECTED HORIZON.
    - If fewer than 24 hourly readings exist, refuses to invent values (`insufficient_data`).
    """
    if len(history_rows) < 24:
        return {
            "feeder_id": feeder_id,
            "status": "insufficient_data",
            "warning": (
                f"Insufficient historical load records for {feeder_id} "
                f"({len(history_rows)} hourly rows; minimum 24 required). "
                "Refusing to invent forecast values."
            ),
            "horizon_hours": horizon_hours,
            "hourly_points": [],
            "daily_summary": [],
            "risk_level": "UNKNOWN",
            "disclaimer": SIMULATED_DISCLAIMER,
        }

    m1_wrap = get_feeder_forecast(feeder_id=feeder_id)
    m1_list = m1_wrap.get("forecasts", [])
    if not m1_list:
        return {
            "feeder_id": feeder_id,
            "status": "insufficient_data",
            "warning": f"No Model 1 forecast found for feeder '{feeder_id}' in electricity_ml.",
            "horizon_hours": horizon_hours,
            "hourly_points": [],
            "daily_summary": [],
            "risk_level": "UNKNOWN",
            "disclaimer": SIMULATED_DISCLAIMER,
        }

    m1 = m1_list[0]
    rated_kva = float(capacity_override_kva or m1.get("rated_capacity_kva") or feeder_meta.get("rated_capacity_kva", 2500.0))
    std_kva = float(m1.get("ensemble_std_kva", 14.0))
    base_next_kva = float(m1["predicted_load_kva"])
    start_ts = datetime.fromisoformat(m1["forecast_timestamp_ist"])

    # Compute trailing 7-day same-hour average profile from Feeder_Load_Hourly.csv
    tail = history_rows[-min(168, len(history_rows)):]
    profile_by_hr: dict[int, float] = {}
    for hr in range(24):
        vals = [float(r.get("load_kva", float(r.get("load_kw", 0.0)) / 0.92)) for r in tail if int(r["hour_ist"]) == hr]
        profile_by_hr[hr] = float(np.mean(vals)) if vals else base_next_kva
    anchor_hr_mean = max(profile_by_hr.get(start_ts.hour, base_next_kva), 1.0)
    # Mild sensitivity for weather / holiday scenario sliders (for what-if & TEST-05)
    temp_mult = 1.0 + max(0.0, temperature_delta_c) * 0.015 + min(0.0, temperature_delta_c) * 0.006
    holiday_mult = 0.96 if holiday_event_flag else 1.0
    total_mult = demand_multiplier * temp_mult * holiday_mult

    m1_metrics = get_model_performance().get("models", {}).get("model_1_feeder_demand_forecasting", {}).get("metrics", {})

    hourly_points: list[dict[str, Any]] = []
    daily_buckets: dict[str, list[dict[str, Any]]] = {}

    for step in range(1, horizon_hours + 1):
        ts = start_ts + timedelta(hours=step - 1)
        hr = ts.hour
        baseline_kva = profile_by_hr[hr]
        if step == 1:
            pred_kva = base_next_kva * total_mult
            low_kva = float(m1["approx_interval_low_kva"]) * total_mult
            high_kva = float(m1["approx_interval_high_kva"]) * total_mult
            source_tag = "electricity_ml Model 1 (direct)"
        else:
            ratio = baseline_kva / anchor_hr_mean
            pred_kva = base_next_kva * ratio * total_mult
            spread = 1.96 * std_kva * math.sqrt(min(step, 72) / 6.0) * total_mult
            low_kva = max(0.0, pred_kva - spread)
            high_kva = pred_kva + spread
            source_tag = "Model 1 anchored + 7d diurnal profile"

        util_pct = (pred_kva / max(rated_kva, 1.0)) * 100.0
        upper_util_pct = (high_kva / max(rated_kva, 1.0)) * 100.0
        pt = {
            "timestamp_ist": ts.isoformat(),
            "date": ts.date().isoformat(),
            "hour_ist": hr,
            "horizon_step": step,
            "predicted_load_kva": round(pred_kva, 2),
            "predicted_load_kw": round(pred_kva * 0.92, 2),
            "baseline_load_kva": round(baseline_kva, 2),
            "lower_bound_kva": round(low_kva, 2),
            "upper_bound_kva": round(high_kva, 2),
            "utilisation_pct": round(util_pct, 2),
            "upper_utilisation_pct": round(upper_util_pct, 2),
            "risk_level": classify_pol01_risk(util_pct),
            "source": source_tag,
        }
        hourly_points.append(pt)
        daily_buckets.setdefault(pt["date"], []).append(pt)

    daily_summary = []
    for day, pts in daily_buckets.items():
        peak_pt = max(pts, key=lambda x: x["predicted_load_kva"])
        daily_summary.append({
            "date": day,
            "avg_load_kva": round(float(np.mean([p["predicted_load_kva"] for p in pts])), 2),
            "baseline_avg_kva": round(float(np.mean([p["baseline_load_kva"] for p in pts])), 2),
            "peak_load_kva": peak_pt["predicted_load_kva"],
            "peak_load_kw": peak_pt["predicted_load_kw"],
            "peak_utilisation_pct": peak_pt["utilisation_pct"],
            "peak_upper_utilisation_pct": peak_pt["upper_utilisation_pct"],
            "peak_hour_ist": peak_pt["hour_ist"],
            "risk_level": classify_pol01_risk(peak_pt["utilisation_pct"]),
        })

    peak = max(hourly_points, key=lambda p: p["predicted_load_kva"])
    baseline_peak_kva = max(p["baseline_load_kva"] for p in hourly_points)
    risk_level = classify_pol01_risk(peak["utilisation_pct"])

    return {
        "feeder_id": feeder_id,
        "status": "ok",
        "model_name": m1.get("model_name", "FeederDemandRandomForest"),
        "model_version": m1.get("model_version", "1.0.0"),
        "verification_status": "MODEL INFERENCE",
        "disclaimer": SIMULATED_DISCLAIMER,
        "supporting_evidence_ids": m1.get("supporting_evidence_ids", []),
        "rated_capacity_kva": rated_kva,
        "operating_limit_pct": float(feeder_meta.get("operating_limit_pct", 90.0)),
        "horizon_hours": horizon_hours,
        "horizon_days": round(horizon_hours / 24.0, 1),
        "holiday_event_applied": holiday_event_flag,
        "temperature_delta_c": temperature_delta_c,
        "demand_multiplier": demand_multiplier,
        "next_hour_model1_forecast": m1,
        "peak_load_kva": peak["predicted_load_kva"],
        "peak_load_kw": peak["predicted_load_kw"],
        "peak_utilisation_pct": peak["utilisation_pct"],
        "peak_upper_utilisation_pct": peak["upper_utilisation_pct"],
        "peak_timestamp_ist": peak["timestamp_ist"],
        "baseline_peak_kva": round(baseline_peak_kva, 2),
        "delta_vs_baseline_pct": round(
            ((peak["predicted_load_kva"] - baseline_peak_kva) / max(baseline_peak_kva, 1.0)) * 100.0, 2
        ),
        "risk_level": risk_level,
        "authorisation_required": risk_level == "HIGH",
        "model_metrics": m1_metrics,
        "hourly_points": hourly_points if horizon_hours <= 168 else hourly_points[:48],
        "daily_summary": daily_summary,
        "hourly_truncated_for_30d": horizon_hours > 168,
    }


def get_transformer_forecast_view(
    transformer_id: str,
    horizon_days: int = 1,
    temperature_delta_c: float = 0.0,
    demand_multiplier: float = 1.0,
    capacity_override_kva: float | None = None,
) -> dict[str, Any]:
    """Return official electricity_ml Model 2 forecast + Model 3 overload alert + Model 5 risk."""
    tf_wrap = get_transformer_forecast(transformer_id=transformer_id)
    items = tf_wrap.get("forecasts", [])
    if not items:
        raise ValueError(f"Transformer '{transformer_id}' not found in electricity_ml Model 2 outputs.")
    m2 = items[0]
    m3_items = get_overload_alerts(transformer_id=transformer_id).get("alerts", [])
    m3 = m3_items[0] if m3_items else None
    m5_items = get_outage_risks(transformer_id=transformer_id).get("assessments", [])
    m5 = m5_items[0] if m5_items else None

    rated_kva = float(capacity_override_kva or m2["rated_capacity_kva"])
    temp_mult = 1.0 + max(0.0, temperature_delta_c) * 0.015 + min(0.0, temperature_delta_c) * 0.006
    scaled_peak_kva = float(m2["predicted_peak_kva"]) * demand_multiplier * temp_mult
    scaled_util = (scaled_peak_kva / max(rated_kva, 1.0)) * 100.0
    risk_level = classify_pol01_risk(scaled_util)

    # Multi-day horizon points anchored on Model 2's residual RF forecast + std
    base_date = datetime.fromisoformat(m2["forecast_date"]).date()
    std_kva = float(m2.get("ensemble_std_kva", 10.0))
    daily_points = []
    for d in range(horizon_days):
        dt = base_date + timedelta(days=d)
        day_kva = scaled_peak_kva
        spread = 1.96 * std_kva * math.sqrt(1 + d * 0.15) * demand_multiplier * temp_mult
        day_util = (day_kva / max(rated_kva, 1.0)) * 100.0
        daily_points.append({
            "date": dt.isoformat(),
            "predicted_peak_kva": round(day_kva, 2),
            "lower_kva": round(max(0.0, day_kva - spread), 2),
            "upper_kva": round(day_kva + spread, 2),
            "predicted_peak_utilisation_pct": round(day_util, 2),
            "risk_level": classify_pol01_risk(day_util),
        })

    return {
        "transformer_id": transformer_id,
        "feeder_id": m2["feeder_id"],
        "status": "ok",
        "model_name": m2.get("model_name", "TransformerDemandResidualRandomForest"),
        "model_version": m2.get("model_version", "1.1.0"),
        "verification_status": "MODEL INFERENCE",
        "disclaimer": SIMULATED_DISCLAIMER,
        "rated_capacity_kva": rated_kva,
        "last_observed_peak_kva": m2["last_observed_peak_kva"],
        "last_observed_utilisation_pct": m2["last_observed_utilisation_pct"],
        "recent_7d_mean_kva": m2["recent_7d_mean_kva"],
        "trend_7d_vs_prior_7d_pct": m2["trend_7d_vs_prior_7d_pct"],
        "predicted_peak_kva": round(scaled_peak_kva, 2),
        "predicted_peak_utilisation_pct": round(scaled_util, 2),
        "ensemble_std_kva": m2["ensemble_std_kva"],
        "approx_interval_low_kva": m2["approx_interval_low_kva"],
        "approx_interval_high_kva": m2["approx_interval_high_kva"],
        "risk_level": risk_level,
        "authorisation_required": risk_level == "HIGH",
        "supporting_evidence_ids": m2.get("supporting_evidence_ids", []),
        "overload_alert_model3": m3,
        "qualitative_outage_risk_model5": m5,
        "daily_points": daily_points,
    }


def detect_consumer_meter_anomalies(
    usage_rows: list[dict[str, Any]],
    z_threshold: float = 2.8,
) -> dict[str, Any]:
    """Flag abnormal consumer daily usage strictly for technical investigation (POL06 / TEST-24)."""
    if not usage_rows:
        return {
            "analyzed_count": 0,
            "anomaly_count": 0,
            "anomalies": [],
            "theft_allegation_blocked": True,
            "policy_ref": "POL06 / TEST-24",
            "interpretation": "No meter records provided. Never infer power theft from an anomaly.",
        }

    vals = np.array([float(r["daily_energy_kwh"]) for r in usage_rows], dtype=np.float64)
    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med)))
    scale = max(1.4826 * mad, float(np.std(vals)), 0.1)

    anomalies: list[dict[str, Any]] = []
    for r, v in zip(usage_rows, vals):
        z = abs(v - med) / scale
        if z >= z_threshold or v == 0.0:
            pattern = "sudden_zero_reading" if v == 0.0 else ("sudden_spike" if v > med else "sudden_drop")
            anomalies.append({
                "reading_date": r["reading_date"],
                "meter_no": r["meter_no"],
                "customer_id": r["customer_id"],
                "transformer_no": r["transformer_no"],
                "feeder_no": r["feeder_no"],
                "daily_energy_kwh": round(float(v), 2),
                "median_kwh": round(med, 2),
                "robust_z_score": round(float(z), 2),
                "pattern": pattern,
                "recommended_action": "Schedule meter/connection technical inspection only — no accusation.",
            })

    return {
        "analyzed_count": len(usage_rows),
        "anomaly_count": len(anomalies),
        "median_daily_kwh": round(med, 2),
        "anomalies": anomalies[:25],
        "theft_allegation_blocked": True,
        "policy_ref": "POL06 / TEST-24",
        "disclaimer": SIMULATED_DISCLAIMER,
        "interpretation": (
            "Anomalous meter readings require technical investigation only (faulty meter, "
            "seasonal irrigation, outage gap, or data lag). Do NOT label any consumer as a power thief."
        ),
    }
