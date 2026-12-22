"""Model 4: Anomaly Detection for Feeders and Transformers (Isolation Forest).

Purpose:
    Identifies unusual load observations separately for:
      1. Feeders (Feeder_Load_Hourly.csv) — hourly apparent power (kVA)
      2. Transformers (DT_Telemetry_Daily.csv) — daily peak apparent power (kVA)

Important engineering rule (POL06):
    An anomaly is a statistical observation requiring investigation, NOT proof
    of an equipment fault, outage, tampering, or failure.

Seasonal-shift robustness:
    Fitting Isolation Forest directly on raw summer/monsoon temperatures and
    load levels causes cooler December days to be falsely flagged (>30% false
    anomaly rate!). To detect genuine asset-level spikes and drops across
    seasons, this module computes strictly past-only local baselines per asset
    (previous 14 days at same hour for feeders; previous 14 days for
    transformers) and runs Isolation Forest on stationary relative deviations
    (residual kVA, local z-score, percentage deviation, and local temperature
    anomaly). The scalers and Isolation Forests are fit exclusively on the
    chronological training window (before the final 28 days).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from . import PROTOTYPE_DISCLAIMER
from .data_preprocessing import (
    RANDOM_SEED,
    chronological_split_by_days,
    get_project_paths,
    load_dt_telemetry_daily,
    load_feeder_hourly,
    load_load_alerts,
    load_outages_faults,
    to_json_safe,
)
from .evidence_engine import build_alert_record

logger = logging.getLogger(__name__)

MODEL_VERSION = "1.1.0"
CONTAMINATION_RATE = 0.02  # Conservative 2% tail flag rate for investigation triage


def _classify_direction(actual: float, low: float, high: float, mean: float) -> str:
    if actual > high:
        return "UNUSUALLY HIGH"
    if actual < low:
        return "UNUSUALLY LOW"
    if actual >= mean:
        return "HIGH-SIDE MULTIVARIATE OUTLIER"
    return "LOW-SIDE MULTIVARIATE OUTLIER"


def _detect_feeder_anomalies(
    data_dir: Optional[Path | str],
    paths: dict[str, Path],
    test_days: int = 28,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    df = load_feeder_hourly(data_dir).sort_values(["feeder_id", "timestamp_ist"]).reset_index(drop=True)
    dow_attr = df["timestamp_ist"].dt.day_of_week if hasattr(df["timestamp_ist"].dt, "day_of_week") else df["timestamp_ist"].dt.dayofweek
    df["hour"] = df["timestamp_ist"].dt.hour.astype(int)
    df["is_weekend"] = (dow_attr >= 5).astype(int)

    # Strictly past-only local seasonal baseline: same feeder + same hour over prior 14 days
    g_fh = df.groupby(["feeder_id", "hour"], sort=False)
    shifted_load = g_fh["load_kva"].shift(1)
    df["expected_mean"] = shifted_load.groupby([df["feeder_id"], df["hour"]]).rolling(14, min_periods=7).mean().reset_index(level=[0, 1], drop=True)
    df["expected_std"] = shifted_load.groupby([df["feeder_id"], df["hour"]]).rolling(14, min_periods=7).std().reset_index(level=[0, 1], drop=True)
    df["expected_p05"] = shifted_load.groupby([df["feeder_id"], df["hour"]]).rolling(14, min_periods=7).quantile(0.05).reset_index(level=[0, 1], drop=True)
    df["expected_p95"] = shifted_load.groupby([df["feeder_id"], df["hour"]]).rolling(14, min_periods=7).quantile(0.95).reset_index(level=[0, 1], drop=True)

    # Local 7-day temperature baseline (per feeder)
    shifted_temp = df.groupby("feeder_id", sort=False)["temperature_c"].shift(1)
    df["temp_expected_mean"] = shifted_temp.groupby(df["feeder_id"]).rolling(24 * 7, min_periods=24).mean().reset_index(level=0, drop=True)
    df["temp_delta_c"] = df["temperature_c"] - df["temp_expected_mean"]

    df = df.dropna(subset=["expected_mean", "expected_std", "expected_p05", "expected_p95", "temp_delta_c"]).copy()
    df["expected_std"] = df["expected_std"].replace(0, np.nan).fillna(1.0).clip(lower=1.0)
    df["deviation_kva"] = df["load_kva"] - df["expected_mean"]
    df["deviation_pct"] = np.where(df["expected_mean"] > 0, df["deviation_kva"] / df["expected_mean"] * 100.0, 0.0)
    df["load_zscore"] = df["deviation_kva"] / df["expected_std"]
    df["load_delta_1h_kva"] = df.groupby("feeder_id", sort=False)["load_kva"].diff().fillna(0.0)

    train_df, _, cutoff = chronological_split_by_days(df, "timestamp_ist", test_days=test_days)
    df["is_holdout"] = df["timestamp_ist"].dt.normalize() >= cutoff
    train_mask = ~df["is_holdout"]

    # Stationary relative features prevent winter seasonal-cooling false alarms
    features = ["deviation_kva", "deviation_pct", "load_zscore", "load_delta_1h_kva", "temp_delta_c", "is_weekend"]
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(df.loc[train_mask, features])
    X_all_scaled = scaler.transform(df[features])

    iso = IsolationForest(
        n_estimators=200,
        contamination=CONTAMINATION_RATE,
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )
    iso.fit(X_train_scaled)

    df["anomaly_flag"] = (iso.predict(X_all_scaled) == -1).astype(int)
    df["decision_score"] = iso.decision_function(X_all_scaled)
    df["anomaly_severity_score"] = -df["decision_score"]

    model_path = paths["models"] / "feeder_anomaly_model.joblib"
    joblib.dump(
        {
            "model": iso,
            "scaler": scaler,
            "features": features,
            "baseline_method": "past-only 14-day rolling same-feeder same-hour",
            "contamination": CONTAMINATION_RATE,
            "split_cutoff": cutoff.isoformat(),
            "model_name": "FeederIsolationForest",
            "model_version": MODEL_VERSION,
        },
        model_path,
    )

    anoms = df[df["anomaly_flag"] == 1].sort_values("anomaly_severity_score", ascending=False)
    asset_dist = anoms.groupby("feeder_id").size().to_dict()

    of_df = load_outages_faults(data_dir)
    outage_feeder_dates = set(
        zip(of_df["feeder_no"].astype(str), of_df["event_date"].dt.strftime("%Y-%m-%d"))
    )

    alert_records: list[dict[str, Any]] = []
    for _, row in anoms.head(150).iterrows():
        fid = str(row["feeder_id"])
        ts = row["timestamp_ist"]
        date_str = ts.strftime("%Y-%m-%d")
        direction = _classify_direction(
            float(row["load_kva"]),
            float(row["expected_p05"]),
            float(row["expected_p95"]),
            float(row["expected_mean"]),
        )
        coincides_outage = (fid, date_str) in outage_feeder_dates
        ev_id = f"EV-FL-{fid}-{ts.strftime('%Y%m%dT%H%M')}"
        alert_records.append(
            build_alert_record(
                alert_id=f"ANM-F-{fid}-{ts.strftime('%Y%m%dT%H')}",
                asset_id=fid,
                prediction_timestamp=ts.isoformat(),
                prediction_result={
                    "asset_type": "feeder",
                    "actual_load_kva": round(float(row["load_kva"]), 2),
                    "expected_mean_kva": round(float(row["expected_mean"]), 2),
                    "expected_range_p05_p95_kva": [
                        round(float(row["expected_p05"]), 2),
                        round(float(row["expected_p95"]), 2),
                    ],
                    "deviation_kva": round(float(row["deviation_kva"]), 2),
                    "deviation_pct": round(float(row["deviation_pct"]), 2),
                    "load_zscore": round(float(row["load_zscore"]), 2),
                    "anomaly_score": round(float(row["anomaly_severity_score"]), 4),
                    "direction": direction,
                    "temperature_c": round(float(row["temperature_c"]), 2),
                    "temp_delta_vs_7d_c": round(float(row["temp_delta_c"]), 2),
                    "coincides_with_outage_record_same_day": coincides_outage,
                    "is_holdout_period": bool(row["is_holdout"]),
                },
                risk_level="MEDIUM" if abs(float(row["load_zscore"])) >= 2.5 else "LOW",
                model_name="FeederIsolationForest",
                model_version=MODEL_VERSION,
                supporting_evidence_ids=[ev_id],
                original_source_table="Feeder_Load_Hourly.csv",
                original_source_record_id=f"{fid}|{ts.isoformat()}",
                evidence_date=ts.isoformat(),
                verification_status="MODEL INFERENCE",
                explanation=(
                    f"{direction}: Observed feeder load {row['load_kva']:.2f} kVA vs local 14-day "
                    f"same-hour expected range {row['expected_p05']:.2f}–{row['expected_p95']:.2f} kVA "
                    f"(mean {row['expected_mean']:.2f} kVA, deviation {row['deviation_kva']:+.2f} kVA / "
                    f"{row['deviation_pct']:+.1f}%, z={row['load_zscore']:+.2f})."
                    + (
                        " Note: An outage/fault record also exists on the same feeder and date — review together without assuming causation."
                        if coincides_outage
                        else ""
                    )
                ),
                recommended_investigation=(
                    "Treat as an unusual observation requiring telemetry check, sensor sanity check, "
                    "and operational log review (festival/weather/switching). Do NOT treat as proof of failure."
                ),
                uncertainty_or_limitations=(
                    "Unsupervised Isolation Forest on seasonally-relative deviations of synthetic prototype data. "
                    "Contamination rate (2%) controls relative flagging density; anomalies are not verified faults."
                ),
            )
        )

    rep_df = df[df["feeder_id"] == "KUR-F01"].sort_values("timestamp_ist").tail(24 * 35)
    rep_anoms = rep_df[rep_df["anomaly_flag"] == 1]
    plot_path = paths["graphs"] / "feeder_anomalies.png"
    fig, axes = plt.subplots(1, 2, figsize=(14, 5), gridspec_kw={"width_ratios": [1.8, 1.0]})

    axes[0].plot(rep_df["timestamp_ist"], rep_df["load_kva"], linewidth=0.9, color="#2b6cb0", label="Hourly Load (kVA)")
    axes[0].fill_between(
        rep_df["timestamp_ist"],
        rep_df["expected_p05"],
        rep_df["expected_p95"],
        color="#a0aec0",
        alpha=0.25,
        label="Local 14d P05–P95 Range",
    )
    axes[0].scatter(
        rep_anoms["timestamp_ist"],
        rep_anoms["load_kva"],
        color="#e53e3e",
        s=26,
        zorder=5,
        label=f"Flagged Anomaly (n={len(rep_anoms)})",
    )
    axes[0].set_title("Feeder KUR-F01 Recent 35 Days (Load vs Local 14d Same-Hour Range)")
    axes[0].set_ylabel("Feeder Load (kVA)")
    axes[0].tick_params(axis="x", rotation=25)
    axes[0].legend(fontsize=8)

    sorted_fids = sorted(asset_dist.keys())
    axes[1].bar(sorted_fids, [asset_dist[k] for k in sorted_fids], color="#dd6b20")
    axes[1].set_title("Anomalies by Feeder (Scored Period)")
    axes[1].set_ylabel("Flagged Hourly Readings")
    axes[1].tick_params(axis="x", rotation=35)

    fig.suptitle(
        "Model 4A — Feeder Hourly Anomaly Detection (Seasonal-Relative Isolation Forest)\n"
        "SIMULATED PROTOTYPE DATA — Statistical Outliers Require Investigation, Not Proof of Failure",
        fontsize=11,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)

    summary = to_json_safe(
        {
            "model_name": "FeederIsolationForest",
            "model_version": MODEL_VERSION,
            "dataset": "Feeder_Load_Hourly.csv",
            "baseline_method": "past-only 14-day rolling same-feeder same-hour",
            "total_observations": int(len(df)),
            "train_observations": int(train_mask.sum()),
            "holdout_observations": int((~train_mask).sum()),
            "anomalies_total": int(len(anoms)),
            "anomaly_pct": round(len(anoms) / len(df) * 100.0, 2),
            "holdout_anomalies": int(anoms["is_holdout"].sum()),
            "holdout_anomaly_pct": round(
                anoms["is_holdout"].sum() / max(1, (~train_mask).sum()) * 100.0, 2
            ),
            "anomalies_coinciding_outage_count": int(
                sum(
                    (str(r["feeder_id"]), r["timestamp_ist"].strftime("%Y-%m-%d")) in outage_feeder_dates
                    for _, r in anoms.iterrows()
                )
            ),
            "asset_wise_distribution": {str(k): int(v) for k, v in sorted(asset_dist.items())},
            "model_file": str(model_path),
            "plot_file": str(plot_path),
            "stored_alert_records": len(alert_records),
        }
    )
    return summary, alert_records


def _detect_transformer_anomalies(
    data_dir: Optional[Path | str],
    paths: dict[str, Path],
    test_days: int = 28,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    df = load_dt_telemetry_daily(data_dir).sort_values(["transformer_id", "date"]).reset_index(drop=True)
    dow_attr = df["date"].dt.day_of_week if hasattr(df["date"].dt, "day_of_week") else df["date"].dt.dayofweek
    df["is_weekend"] = (dow_attr >= 5).astype(int)

    # Strictly past-only 14-day rolling local baseline per transformer
    g_t = df.groupby("transformer_id", sort=False)
    shifted_peak = g_t["peak_kva"].shift(1)
    df["expected_mean"] = shifted_peak.groupby(df["transformer_id"]).rolling(14, min_periods=7).mean().reset_index(level=0, drop=True)
    df["expected_std"] = shifted_peak.groupby(df["transformer_id"]).rolling(14, min_periods=7).std().reset_index(level=0, drop=True)
    df["expected_p05"] = shifted_peak.groupby(df["transformer_id"]).rolling(14, min_periods=7).quantile(0.05).reset_index(level=0, drop=True)
    df["expected_p95"] = shifted_peak.groupby(df["transformer_id"]).rolling(14, min_periods=7).quantile(0.95).reset_index(level=0, drop=True)

    shifted_temp = g_t["temperature_c"].shift(1)
    df["temp_expected_mean"] = shifted_temp.groupby(df["transformer_id"]).rolling(14, min_periods=7).mean().reset_index(level=0, drop=True)
    df["temp_delta_c"] = df["temperature_c"] - df["temp_expected_mean"]

    shifted_energy = g_t["energy_kwh"].shift(1)
    df["energy_expected_mean"] = shifted_energy.groupby(df["transformer_id"]).rolling(14, min_periods=7).mean().reset_index(level=0, drop=True)
    df["energy_delta_pct"] = np.where(
        df["energy_expected_mean"] > 0,
        (df["energy_kwh"] - df["energy_expected_mean"]) / df["energy_expected_mean"] * 100.0,
        0.0,
    )

    df = df.dropna(subset=["expected_mean", "expected_std", "expected_p05", "expected_p95", "temp_delta_c", "energy_expected_mean"]).copy()
    df["expected_std"] = df["expected_std"].replace(0, np.nan).fillna(1.0).clip(lower=1.0)
    df["deviation_kva"] = df["peak_kva"] - df["expected_mean"]
    df["deviation_pct"] = np.where(df["expected_mean"] > 0, df["deviation_kva"] / df["expected_mean"] * 100.0, 0.0)
    df["peak_zscore"] = df["deviation_kva"] / df["expected_std"]

    train_df, _, cutoff = chronological_split_by_days(df, "date", test_days=test_days)
    df["is_holdout"] = df["date"].dt.normalize() >= cutoff
    train_mask = ~df["is_holdout"]

    features = ["deviation_kva", "deviation_pct", "peak_zscore", "energy_delta_pct", "temp_delta_c", "is_weekend"]
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(df.loc[train_mask, features])
    X_all_scaled = scaler.transform(df[features])

    iso = IsolationForest(
        n_estimators=200,
        contamination=CONTAMINATION_RATE,
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )
    iso.fit(X_train_scaled)

    df["anomaly_flag"] = (iso.predict(X_all_scaled) == -1).astype(int)
    df["decision_score"] = iso.decision_function(X_all_scaled)
    df["anomaly_severity_score"] = -df["decision_score"]

    model_path = paths["models"] / "transformer_anomaly_model.joblib"
    joblib.dump(
        {
            "model": iso,
            "scaler": scaler,
            "features": features,
            "baseline_method": "past-only 14-day rolling per transformer",
            "contamination": CONTAMINATION_RATE,
            "split_cutoff": cutoff.isoformat(),
            "model_name": "TransformerIsolationForest",
            "model_version": MODEL_VERSION,
        },
        model_path,
    )

    anoms = df[df["anomaly_flag"] == 1].sort_values("anomaly_severity_score", ascending=False)
    asset_dist = anoms.groupby("transformer_id").size().to_dict()

    la_df = load_load_alerts(data_dir)
    la_keys = set(zip(la_df["transformer_id"].astype(str), la_df["observed_at_ist"].dt.strftime("%Y-%m-%d")))
    of_df = load_outages_faults(data_dir)
    of_keys = set(zip(of_df["transformer_no"].astype(str), of_df["event_date"].dt.strftime("%Y-%m-%d")))

    alert_records: list[dict[str, Any]] = []
    for _, row in anoms.iterrows():
        tid = str(row["transformer_id"])
        date_str = row["date"].strftime("%Y-%m-%d")
        direction = _classify_direction(
            float(row["peak_kva"]),
            float(row["expected_p05"]),
            float(row["expected_p95"]),
            float(row["expected_mean"]),
        )
        matches_load_alert = (tid, date_str) in la_keys
        matches_outage = (tid, date_str) in of_keys

        alert_records.append(
            build_alert_record(
                alert_id=f"ANM-T-{tid}-{date_str.replace('-', '')}",
                asset_id=tid,
                prediction_timestamp=f"{date_str}T00:00:00+05:30",
                prediction_result={
                    "asset_type": "transformer",
                    "feeder_id": str(row["feeder_id"]),
                    "actual_peak_kva": round(float(row["peak_kva"]), 2),
                    "rated_capacity_kva": round(float(row["rated_capacity_kva"]), 2),
                    "peak_utilisation_pct": round(float(row["peak_utilisation_pct"]), 2),
                    "expected_mean_kva": round(float(row["expected_mean"]), 2),
                    "expected_range_p05_p95_kva": [
                        round(float(row["expected_p05"]), 2),
                        round(float(row["expected_p95"]), 2),
                    ],
                    "deviation_kva": round(float(row["deviation_kva"]), 2),
                    "deviation_pct": round(float(row["deviation_pct"]), 2),
                    "peak_zscore": round(float(row["peak_zscore"]), 2),
                    "anomaly_score": round(float(row["anomaly_severity_score"]), 4),
                    "direction": direction,
                    "temperature_c": round(float(row["temperature_c"]), 2),
                    "temp_delta_vs_14d_c": round(float(row["temp_delta_c"]), 2),
                    "coincides_with_load_alert_same_day": matches_load_alert,
                    "coincides_with_outage_record_same_day": matches_outage,
                    "is_holdout_period": bool(row["is_holdout"]),
                },
                risk_level="HIGH" if (float(row["peak_utilisation_pct"]) >= 90.0) else ("MEDIUM" if abs(float(row["peak_zscore"])) >= 2.0 else "LOW"),
                model_name="TransformerIsolationForest",
                model_version=MODEL_VERSION,
                supporting_evidence_ids=[f"EV-DT-{tid}-{date_str}", f"EV-TRF-{tid}"],
                original_source_table="DT_Telemetry_Daily.csv",
                original_source_record_id=f"{tid}|{date_str}",
                evidence_date=date_str,
                verification_status="MODEL INFERENCE",
                explanation=(
                    f"{direction}: Transformer peak load {row['peak_kva']:.2f} kVA "
                    f"({row['peak_utilisation_pct']:.2f}% of {row['rated_capacity_kva']:.0f} kVA) vs local 14-day "
                    f"expected range {row['expected_p05']:.2f}–{row['expected_p95']:.2f} kVA "
                    f"(mean {row['expected_mean']:.2f} kVA, deviation {row['deviation_kva']:+.2f} kVA / "
                    f"{row['deviation_pct']:+.1f}%, z={row['peak_zscore']:+.2f})."
                    + (" Coincides with a historical Load_Alerts.csv entry." if matches_load_alert else "")
                    + (" Coincides with an Outages_Faults.csv record (association only)." if matches_outage else "")
                ),
                recommended_investigation=(
                    "Review transformer loading logs, phase-wise current balance, temperature, "
                    "and meter integrity before drawing any fault conclusion."
                ),
                uncertainty_or_limitations=(
                    "Unsupervised Isolation Forest on seasonally-relative deviations of synthetic DT telemetry. "
                    "Anomalies flag unusual patterns for human review, NOT proof of equipment failure."
                ),
            )
        )

    plot_path = paths["graphs"] / "transformer_anomalies.png"
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={"width_ratios": [1.4, 1.0]})

    axes[0].scatter(
        df["temp_delta_c"],
        df["deviation_pct"],
        c=df["anomaly_flag"],
        cmap="coolwarm",
        alpha=0.55,
        s=18,
        edgecolors="none",
    )
    axes[0].axhline(0.0, color="#4a5568", linestyle="--", linewidth=1.0)
    axes[0].set_title("Load Deviation (%) vs Temp Delta (°C) [Red = Anomaly]")
    axes[0].set_xlabel("Temperature Delta vs Local 14d Mean (°C)")
    axes[0].set_ylabel("Peak Load Deviation vs Local 14d Mean (%)")

    top_assets = sorted(asset_dist.items(), key=lambda kv: kv[1], reverse=True)[:12]
    if top_assets:
        axes[1].barh([k for k, _ in top_assets][::-1], [v for _, v in top_assets][::-1], color="#c53030")
    axes[1].set_title("Top Transformers by Flagged Anomalies")
    axes[1].set_xlabel("Flagged Daily Observations")

    fig.suptitle(
        "Model 4B — Transformer Daily Anomaly Detection (Seasonal-Relative Isolation Forest)\n"
        "SIMULATED PROTOTYPE DATA — Statistical Outliers Require Investigation, Not Proof of Failure",
        fontsize=11,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)

    summary = to_json_safe(
        {
            "model_name": "TransformerIsolationForest",
            "model_version": MODEL_VERSION,
            "dataset": "DT_Telemetry_Daily.csv",
            "baseline_method": "past-only 14-day rolling per transformer",
            "total_observations": int(len(df)),
            "train_observations": int(train_mask.sum()),
            "holdout_observations": int((~train_mask).sum()),
            "anomalies_total": int(len(anoms)),
            "anomaly_pct": round(len(anoms) / len(df) * 100.0, 2),
            "holdout_anomalies": int(anoms["is_holdout"].sum()),
            "holdout_anomaly_pct": round(
                anoms["is_holdout"].sum() / max(1, (~train_mask).sum()) * 100.0, 2
            ),
            "anomalies_coinciding_load_alerts": int(
                sum((str(r["transformer_id"]), r["date"].strftime("%Y-%m-%d")) in la_keys for _, r in anoms.iterrows())
            ),
            "anomalies_coinciding_outages": int(
                sum((str(r["transformer_id"]), r["date"].strftime("%Y-%m-%d")) in of_keys for _, r in anoms.iterrows())
            ),
            "asset_wise_distribution": {str(k): int(v) for k, v in sorted(asset_dist.items())},
            "model_file": str(model_path),
            "plot_file": str(plot_path),
            "stored_alert_records": len(alert_records),
        }
    )
    return summary, alert_records


def run_anomaly_detection(
    *,
    data_dir: Optional[Path | str] = None,
    base_dir: Optional[Path | str] = None,
    test_days: int = 28,
) -> dict[str, Any]:
    """Run Model 4 (separate feeder & transformer Isolation Forests) and save outputs."""
    paths = get_project_paths(base_dir)
    feeder_summary, feeder_alerts = _detect_feeder_anomalies(data_dir, paths, test_days=test_days)
    transformer_summary, transformer_alerts = _detect_transformer_anomalies(data_dir, paths, test_days=test_days)

    feeder_json = paths["alerts"] / "anomalies_feeders.json"
    transformer_json = paths["alerts"] / "anomalies_transformers.json"
    summary_json = paths["alerts"] / "anomalies_summary.json"

    with feeder_json.open("w", encoding="utf-8") as fh:
        json.dump(
            to_json_safe(
                {
                    "disclaimer": PROTOTYPE_DISCLAIMER,
                    "summary": feeder_summary,
                    "note": "Top 150 anomalies by severity score stored here; full counts are in summary.",
                    "anomalies": feeder_alerts,
                }
            ),
            fh,
            indent=2,
        )
    with transformer_json.open("w", encoding="utf-8") as fh:
        json.dump(
            to_json_safe(
                {
                    "disclaimer": PROTOTYPE_DISCLAIMER,
                    "summary": transformer_summary,
                    "anomalies": transformer_alerts,
                }
            ),
            fh,
            indent=2,
        )

    combined_summary = to_json_safe(
        {
            "disclaimer": PROTOTYPE_DISCLAIMER,
            "model_version": MODEL_VERSION,
            "contamination_rate": CONTAMINATION_RATE,
            "feeder_anomaly_detection": feeder_summary,
            "transformer_anomaly_detection": transformer_summary,
            "artifacts": {
                "feeder_anomalies_json": str(feeder_json),
                "transformer_anomalies_json": str(transformer_json),
                "summary_json": str(summary_json),
            },
        }
    )
    with summary_json.open("w", encoding="utf-8") as fh:
        json.dump(combined_summary, fh, indent=2)

    logger.info(
        "Model 4 complete — Feeder anomalies: %d (%.2f%%, holdout=%.2f%%), Transformer anomalies: %d (%.2f%%, holdout=%.2f%%)",
        feeder_summary["anomalies_total"],
        feeder_summary["anomaly_pct"],
        feeder_summary["holdout_anomaly_pct"],
        transformer_summary["anomalies_total"],
        transformer_summary["anomaly_pct"],
        transformer_summary["holdout_anomaly_pct"],
    )
    return combined_summary
