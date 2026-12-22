"""Runtime loader & inference adapter for the V6-trained Kurnool models (`models/v6/`)."""

from __future__ import annotations

import json
import math
import threading
from datetime import datetime, timedelta
from typing import Any

import joblib
import numpy as np
import pandas as pd

from app.agents.meter_health_agent import MeterHealthAgent
from app.ml.train_v6 import (
    FEEDER_FEATURES,
    TX_FEATURES,
    V6_DATA_DIR,
    V6_MODELS_DIR,
)
from app.schemas.meter_health import MeterHealthRequest, SmartMeterReading

_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _load(name: str) -> dict[str, Any]:
    path = V6_MODELS_DIR / f"{name}.joblib"
    if not path.exists():
        raise FileNotFoundError(
            f"V6 model '{name}' not found at {path}. Run `python -m app.ml.train_v6` first."
        )
    mtime = path.stat().st_mtime
    with _lock:
        hit = _cache.get(name)
        if hit and hit[0] == mtime:
            return hit[1]
        bundle = joblib.load(path)
        _cache[name] = (mtime, bundle)
        return bundle


def classify_v6_risk(util_pct: float) -> str:
    if util_pct >= 90.0:
        return "HIGH"
    if util_pct >= 70.0:
        return "MEDIUM"
    return "LOW"


def get_v6_models_status() -> dict[str, Any]:
    meta_path = V6_MODELS_DIR / "metadata.json"
    if not meta_path.exists():
        return {"trained": False, "models_dir": str(V6_MODELS_DIR), "models": {}}
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    data["trained"] = True
    return data


def predict_v6_feeder(feeder_id: str, horizon_hours: int = 24, temperature_delta_c: float = 0.0) -> dict[str, Any]:
    bundle = _load("v6_feeder_demand")
    tails = bundle["recent_tails"]
    if feeder_id not in tails:
        raise ValueError(f"Feeder '{feeder_id}' not found in V6 models (available: {sorted(tails.keys())}).")

    rows = tails[feeder_id]
    rated_kva = float(bundle["cap_map"].get(feeder_id, rows[-1]["rated_capacity_kva"]))
    f_idx = float(bundle["feeder_map"][feeder_id])
    res_std = float(bundle["residual_std_kva"])
    base_temp = float(np.mean([float(r["temperature_c"]) for r in rows[-24:]]))
    base_rain = float(np.mean([float(r["rainfall_mm"]) for r in rows[-24:]]))
    buf = [float(r["load_kva"]) for r in rows]
    last_ts = datetime.fromisoformat(str(rows[-1]["timestamp_ist"]))

    # 7-day same-hour baseline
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
            "risk_level": classify_v6_risk(util),
        }
        points.append(pt)
        daily.setdefault(pt["date"], []).append(pt)

    peak = max(points, key=lambda p: p["predicted_load_kva"])
    return {
        "feeder_id": feeder_id,
        "model": "v6_feeder_demand",
        "rated_capacity_kva": rated_kva,
        "current_load_kva": round(float(rows[-1]["load_kva"]), 2),
        "horizon_hours": horizon_hours,
        "peak_load_kva": peak["predicted_load_kva"],
        "peak_utilisation_pct": peak["utilisation_pct"],
        "peak_timestamp_ist": peak["timestamp_ist"],
        "risk_level": classify_v6_risk(peak["utilisation_pct"]),
        "is_mock_threshold": True,
        "metrics": bundle["metadata"]["test_metrics"],
        "hourly_points": points if horizon_hours <= 168 else points[:48],
        "daily_summary": [
            {
                "date": d,
                "peak_load_kva": max(x["predicted_load_kva"] for x in pts),
                "peak_utilisation_pct": max(x["utilisation_pct"] for x in pts),
                "risk_level": classify_v6_risk(max(x["utilisation_pct"] for x in pts)),
            }
            for d, pts in daily.items()
        ],
    }


def predict_v6_transformer(transformer_id: str, horizon_days: int = 7, temperature_delta_c: float = 0.0) -> dict[str, Any]:
    bundle = _load("v6_transformer_demand")
    tails = bundle["recent_tails"]
    if transformer_id not in tails:
        raise ValueError(f"Transformer '{transformer_id}' not found in V6 models (available: {sorted(tails.keys())}).")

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
            "risk_level": classify_v6_risk(util),
        })

    peak = max(daily, key=lambda x: x["predicted_peak_kva"])
    return {
        "transformer_id": transformer_id,
        "feeder_id": bundle["feeder_of_tx"].get(transformer_id),
        "model": "v6_transformer_demand",
        "rated_capacity_kva": rated_kva,
        "current_peak_kva": round(float(rows[-1]["peak_kva"]), 2),
        "predicted_peak_kva": peak["predicted_peak_kva"],
        "predicted_peak_utilisation_pct": peak["predicted_peak_utilisation_pct"],
        "overload_probability_high": round(max_prob, 4),
        "risk_level": classify_v6_risk(peak["predicted_peak_utilisation_pct"]),
        "is_mock_threshold": True,
        "metrics": bundle["metadata"]["test_metrics"],
        "classifier_metrics": bundle["metadata"]["overload_classifier_test_metrics"],
        "daily_points": daily,
    }


async def evaluate_meter_agent_blind_on_v6_demo() -> dict[str, Any]:
    """Run MeterHealthAgent BLIND on V6's 96 held-out `customer_meter_interval_demo` rows.

    Strips `expected_fault_label` before inference so there is zero leakage, then compares
    the agent's diagnosis against the held-out labels.
    """
    df = pd.read_csv(V6_DATA_DIR / "customers.csv", low_memory=False)
    demo = df[df.record_type == "customer_meter_interval_demo"].copy()
    readings: list[SmartMeterReading] = []
    label_summary: dict[str, dict[str, int]] = {}

    for r in demo.to_dict("records"):
        mid = str(r["meter_id"])
        lbl = str(r.get("expected_fault_label", "UNKNOWN"))
        label_summary.setdefault(mid, {})
        label_summary[mid][lbl] = label_summary[mid].get(lbl, 0) + 1

        comm_raw = str(r.get("communication_status", "ONLINE")).upper()
        comm = "OK" if comm_raw in {"ONLINE", "OK"} else "FAIL"
        diag_raw = str(r.get("diagnostic_code", "NORMAL")).upper()
        diag = "NONE" if diag_raw in {"NORMAL", "NONE", "OK"} else diag_raw
        out_bool = str(r.get("outage_event", "0")).strip().lower() in {"1", "true", "yes"}

        readings.append(
            SmartMeterReading(
                meter_id=mid,
                timestamp=str(r["timestamp_ist"]),
                voltage_v=None if pd.isna(r.get("voltage_v")) else float(r["voltage_v"]),
                current_a=None if pd.isna(r.get("current_a")) else float(r["current_a"]),
                active_power_kw=None if pd.isna(r.get("active_power_kw")) else float(r["active_power_kw"]),
                power_factor=None if pd.isna(r.get("power_factor")) else float(r["power_factor"]),
                cumulative_energy_kwh=None if pd.isna(r.get("register_kwh")) else float(r["register_kwh"]),
                communication_status=comm,
                diagnostic_error_code=diag,
                outage_event=out_bool,
                feeder_id=str(r.get("baseline_feeder_id", "KUR-F01")),
                transformer_id=str(r.get("transformer_id", "KUR-DT-01")),
                consumer_category=str(r.get("consumer_category", "Residential")),
            )
        )

    res = await MeterHealthAgent().analyze(MeterHealthRequest(readings=readings))
    return {
        "rows_evaluated_blind": len(readings),
        "held_out_labels_by_meter_post_hoc": label_summary,
        "agent_assessments": [
            {
                "meter_id": a.meter_id,
                "category": a.assessment_category.value,
                "anomaly_score": a.anomaly_score,
                "triggered_checks": [c.check_name for c in a.triggered_diagnostic_checks if c.triggered],
                "probable_causes": a.probable_causes,
            }
            for a in res.assessments
        ],
        "disclaimer": (
            "Held-out demonstration rows ONLY; expected_fault_label was stripped before "
            "inference and NEVER used for training."
        ),
    }
