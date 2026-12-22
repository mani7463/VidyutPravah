"""Model 3: Evidence-Based Transformer Overload Intelligence.

Purpose:
    Combines Model 2 transformer peak demand forecasts (kVA) with rated
    capacity (kVA), documented prototype risk thresholds (POL01), historical
    Load_Alerts.csv, Maintenance.csv, and Field_Inspection_Records.csv to
    produce fully traceable, explainable overload assessments.

Thresholds (from Mock_RAG_Rules.csv POL01):
    - LOW:    < 70%
    - MEDIUM: 70% to < 90%
    - HIGH:   >= 90%

Unit integrity:
    Always compares apparent power (kVA) against rated capacity (kVA). Active
    power (kW) is never divided directly by rated kVA.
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
import pandas as pd

from . import PROTOTYPE_DISCLAIMER
from .data_preprocessing import (
    RISK_THRESHOLD_HIGH,
    RISK_THRESHOLD_MEDIUM,
    classify_utilisation_risk,
    compute_utilisation_pct,
    get_project_paths,
    load_dt_telemetry_daily,
    load_field_inspections,
    load_load_alerts,
    load_maintenance,
    load_transformers_metadata,
    safe_iso,
    to_json_safe,
)
from .evidence_engine import build_alert_record
from .transformer_forecasting import generate_next_day_transformer_forecasts

logger = logging.getLogger(__name__)

MODEL_NAME = "OverloadIntelligenceEngine"
MODEL_VERSION = "1.0.0"


def _recommended_action_for_risk(risk_level: str) -> str:
    if risk_level == "HIGH":
        return (
            "Verify actual loading, phase-wise current, oil/winding temperature, "
            "and equipment condition through supervisor-approved field inspection. "
            "Do not perform live switching from this prototype output."
        )
    if risk_level == "MEDIUM":
        return (
            "Monitor upcoming evening peak loading trend, verify phase balance, "
            "and schedule preventive inspection review if demand keeps rising."
        )
    return (
        "Continue routine telemetry monitoring. No immediate overload action "
        "indicated by the simulated forecast."
    )


def run_overload_intelligence(
    *,
    data_dir: Optional[Path | str] = None,
    base_dir: Optional[Path | str] = None,
    forecasts_df: Optional[pd.DataFrame] = None,
) -> dict[str, Any]:
    """Assess overload risk for all 24 transformers with full source evidence."""
    paths = get_project_paths(base_dir)
    dt_df = load_dt_telemetry_daily(data_dir)
    tr_df = load_transformers_metadata(data_dir).set_index("transformer_id")
    alerts_hist = load_load_alerts(data_dir)
    maint_df = load_maintenance(data_dir)
    insp_df = load_field_inspections(data_dir)

    # Obtain Model 2 forecasts (use saved model if not passed directly)
    if forecasts_df is None:
        model_path = paths["models"] / "transformer_demand_model.joblib"
        if not model_path.exists():
            raise FileNotFoundError(
                f"Model 2 artifact not found at '{model_path}'. Run transformer_forecasting first."
            )
        bundle = joblib.load(model_path)
        forecasts_df = generate_next_day_transformer_forecasts(dt_df, bundle["pipeline"])

    alerts: list[dict[str, Any]] = []
    cutoff_date = dt_df["date"].max()
    last_30d_start = cutoff_date - pd.Timedelta(days=29)

    for idx, row in forecasts_df.iterrows():
        tid = str(row["transformer_id"])
        fid = str(row["feeder_id"])
        # Always pull rated capacity from asset registry first, fallback to telemetry
        rated_cap = float(tr_df.loc[tid, "rated_capacity_kva"]) if tid in tr_df.index else float(row["rated_capacity_kva"])
        asset_cond = str(tr_df.loc[tid, "asset_condition"]) if tid in tr_df.index else "Unknown"
        install_year = int(tr_df.loc[tid, "installation_year"]) if tid in tr_df.index else None

        pred_kva = float(row["predicted_peak_kva"])
        pred_util = float(compute_utilisation_pct(pred_kva, rated_cap))
        risk_level = classify_utilisation_risk(pred_util)
        trend_pct = float(row.get("trend_7d_vs_prior_7d_pct", 0.0))

        # Historical DT telemetry statistics (strictly factual, no invention)
        t_hist = dt_df[dt_df["transformer_id"] == tid].sort_values("date")
        t_30d = t_hist[t_hist["date"] >= last_30d_start]
        hist_high_days_30d = int((t_30d["peak_utilisation_pct"] >= RISK_THRESHOLD_HIGH).sum())
        hist_max_util_all = float(t_hist["peak_utilisation_pct"].max()) if not t_hist.empty else 0.0
        latest_date_str = str(row["last_observed_date"])

        # Real historical Load_Alerts.csv rows (never invented)
        la_match = alerts_hist[alerts_hist["transformer_id"] == tid].sort_values("observed_at_ist", ascending=False)
        hist_alerts_list = [
            {
                "alert_id": str(r["alert_id"]),
                "observed_at_ist": safe_iso(r["observed_at_ist"]),
                "utilisation_pct": round(float(r["utilisation_pct"]), 2),
                "risk_label": str(r["risk_label"]),
                "verification_status": "SIMULATED",
                "evidence_id": f"EV-LA-{r['alert_id']}",
            }
            for _, r in la_match.head(5).iterrows()
        ]

        # Real Maintenance.csv records
        mn_match = maint_df[maint_df["transformer_no"] == tid].sort_values("scheduled_or_actual_date", ascending=False)
        maint_list = [
            {
                "maintenance_id": str(r["maintenance_id"]),
                "date": safe_iso(r["scheduled_or_actual_date"]),
                "type": str(r["maintenance_type"]),
                "status": str(r["maintenance_status"]),
                "findings": str(r["findings"]),
                "evidence_id": f"EV-{r['maintenance_id']}",
            }
            for _, r in mn_match.head(5).iterrows()
        ]

        # Real Field_Inspection_Records.csv entries
        ins_match = insp_df[insp_df["asset_id"] == tid].sort_values("recorded_at_ist", ascending=False)
        insp_list = [
            {
                "inspection_id": str(r["inspection_id"]),
                "recorded_at_ist": safe_iso(r["recorded_at_ist"]),
                "inspection_status": str(r["inspection_status"]),
                "finding": str(r["finding"]),
                "supervisor_approval_status": str(r["supervisor_approval_status"]),
                "evidence_id": f"EV-{r['inspection_id']}",
            }
            for _, r in ins_match.head(5).iterrows()
        ]

        # Collect supporting evidence IDs from real records only
        ev_ids = [f"EV-DT-{tid}-{latest_date_str}", f"EV-TRF-{tid}"]
        ev_ids.extend([h["evidence_id"] for h in hist_alerts_list[:3]])
        ev_ids.extend([m["evidence_id"] for m in maint_list[:3]])
        ev_ids.extend([i["evidence_id"] for i in insp_list[:3]])

        # Structured transparent explanation
        reasons: list[str] = [
            f"Predicted peak loading is {pred_kva:.2f} kVA against rated capacity {rated_cap:.0f} kVA "
            f"({pred_util:.2f}% utilisation; unit verified kVA/kVA)."
        ]
        if risk_level == "HIGH":
            reasons.append(f"Forecast utilisation exceeds the simulated {RISK_THRESHOLD_HIGH:.0f}% HIGH threshold (POL01).")
        elif risk_level == "MEDIUM":
            reasons.append(
                f"Forecast utilisation lies in the simulated {RISK_THRESHOLD_MEDIUM:.0f}%–<{RISK_THRESHOLD_HIGH:.0f}% MEDIUM band (POL01)."
            )
        else:
            reasons.append(f"Forecast utilisation is below the simulated {RISK_THRESHOLD_MEDIUM:.0f}% LOW threshold (POL01).")

        if trend_pct > 2.0:
            reasons.append(f"Recent 7-day average peak demand rose +{trend_pct:.2f}% vs prior 7 days.")
        elif trend_pct < -2.0:
            reasons.append(f"Recent 7-day average peak demand declined {trend_pct:.2f}% vs prior 7 days.")
        else:
            reasons.append(f"Recent 7-day average peak demand is stable ({trend_pct:+.2f}% vs prior 7 days).")

        if len(la_match) > 0:
            reasons.append(
                f"{len(la_match)} historical simulated HIGH load alert(s) exist in Load_Alerts.csv "
                f"(most recent: {hist_alerts_list[0]['observed_at_ist'][:10]} at {hist_alerts_list[0]['utilisation_pct']:.2f}%)."
            )
        else:
            reasons.append("No historical overload alerts exist for this transformer in Load_Alerts.csv.")

        if len(mn_match) > 0:
            delayed = int((mn_match["maintenance_status"] == "Delayed").sum())
            reasons.append(
                f"{len(mn_match)} maintenance record(s) found ({delayed} delayed); "
                f"latest: {maint_list[0]['type']} ({maint_list[0]['status']})."
            )
        else:
            reasons.append("No maintenance records found in Maintenance.csv for this transformer.")

        if len(ins_match) > 0:
            reasons.append(
                f"{len(ins_match)} field inspection record(s) found; "
                f"latest: {insp_list[0]['inspection_status']} ({insp_list[0]['finding']})."
            )
        else:
            reasons.append("No field inspection records found in Field_Inspection_Records.csv for this transformer.")

        alert = build_alert_record(
            alert_id=f"OVL-{row['forecast_date'].replace('-', '')}-{tid}",
            asset_id=tid,
            prediction_timestamp=f"{row['forecast_date']}T00:00:00+05:30",
            prediction_result={
                "rated_capacity_kva": round(rated_cap, 2),
                "predicted_peak_kva": round(pred_kva, 2),
                "predicted_utilisation_pct": round(pred_util, 2),
                "ensemble_std_kva": round(float(row.get("ensemble_std_kva", 0.0)), 2),
                "measurement_unit": "kVA",
                "calculated_risk_vs_verified_event": (
                    "CALCULATED MODEL RISK — NOT a verified historical or live overload event"
                ),
            },
            risk_level=risk_level,
            model_name=MODEL_NAME,
            model_version=MODEL_VERSION,
            supporting_evidence_ids=ev_ids,
            original_source_table="DT_Telemetry_Daily.csv; Transformers.csv; Load_Alerts.csv; Maintenance.csv; Field_Inspection_Records.csv",
            original_source_record_id=f"{tid}|{latest_date_str}",
            evidence_date=latest_date_str,
            verification_status="MODEL INFERENCE",
            explanation=" ".join(reasons),
            recommended_investigation=_recommended_action_for_risk(risk_level),
            uncertainty_or_limitations=(
                "SIMULATED DEMONSTRATION: Derived from synthetic DT telemetry and Model 2 forecasts "
                "(assumed PF=0.92). Prototype POL01 thresholds are not utility-approved operating limits. "
                "Load_Alerts.csv coverage ends 2026-11-20; recent days are checked via DT_Telemetry_Daily.csv."
            ),
            extra={
                "feeder_id": fid,
                "asset_condition": asset_cond,
                "installation_year": install_year,
                "recent_7d_trend_pct": round(trend_pct, 2),
                "dt_days_ge_90_last_30d": hist_high_days_30d,
                "dt_historical_max_utilisation_pct": round(hist_max_util_all, 2),
                "historical_load_alerts_total": int(len(la_match)),
                "historical_load_alerts_sample": hist_alerts_list,
                "maintenance_records_total": int(len(mn_match)),
                "maintenance_records": maint_list,
                "inspection_records_total": int(len(ins_match)),
                "inspection_records": insp_list,
            },
        )
        alerts.append(alert)

    # Save JSON and flattened CSV
    json_path = paths["alerts"] / "overload_alerts.json"
    csv_path = paths["alerts"] / "overload_alerts.csv"
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(
            to_json_safe(
                {
                    "disclaimer": PROTOTYPE_DISCLAIMER,
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                    "thresholds_pol01": {
                        "LOW": f"< {RISK_THRESHOLD_MEDIUM:.0f}%",
                        "MEDIUM": f"{RISK_THRESHOLD_MEDIUM:.0f}% to < {RISK_THRESHOLD_HIGH:.0f}%",
                        "HIGH": f">= {RISK_THRESHOLD_HIGH:.0f}%",
                    },
                    "total_transformers": len(alerts),
                    "risk_distribution": pd.Series([a["risk_level"] for a in alerts]).value_counts().to_dict(),
                    "alerts": alerts,
                }
            ),
            fh,
            indent=2,
        )

    flat_rows = [
        {
            "alert_id": a["alert_id"],
            "transformer_id": a["asset_id"],
            "feeder_id": a["feeder_id"],
            "forecast_date": a["prediction_timestamp"][:10],
            "rated_capacity_kva": a["prediction_result"]["rated_capacity_kva"],
            "predicted_peak_kva": a["prediction_result"]["predicted_peak_kva"],
            "predicted_utilisation_pct": a["prediction_result"]["predicted_utilisation_pct"],
            "risk_level": a["risk_level"],
            "recent_7d_trend_pct": a["recent_7d_trend_pct"],
            "dt_days_ge_90_last_30d": a["dt_days_ge_90_last_30d"],
            "historical_load_alerts_total": a["historical_load_alerts_total"],
            "maintenance_records_total": a["maintenance_records_total"],
            "inspection_records_total": a["inspection_records_total"],
            "verification_status": a["verification_status"],
            "supporting_evidence_ids": ";".join(a["supporting_evidence_ids"]),
        }
        for a in alerts
    ]
    pd.DataFrame(flat_rows).to_csv(csv_path, index=False)

    # Chart: Predicted utilisation % across all 24 transformers with POL01 thresholds
    plot_path = paths["graphs"] / "transformer_overload_utilisation.png"
    df_plot = pd.DataFrame(flat_rows).sort_values("predicted_utilisation_pct", ascending=True)
    color_map = {"LOW": "#2f855a", "MEDIUM": "#d69e2e", "HIGH": "#c53030"}
    colors = [color_map.get(r, "#718096") for r in df_plot["risk_level"]]

    fig, ax = plt.subplots(figsize=(10, 7.2))
    ax.barh(df_plot["transformer_id"], df_plot["predicted_utilisation_pct"], color=colors)
    ax.axvline(RISK_THRESHOLD_MEDIUM, color="#d69e2e", linestyle="--", linewidth=1.4, label="MEDIUM threshold (70%)")
    ax.axvline(RISK_THRESHOLD_HIGH, color="#c53030", linestyle="--", linewidth=1.4, label="HIGH threshold (90%)")
    ax.set_xlabel("Predicted Peak Utilisation (%) [kVA / Rated kVA × 100]")
    ax.set_title(
        "Model 3 — Transformer Next-Day Predicted Utilisation & Risk Levels\n"
        "SIMULATED PROTOTYPE DATA — Model Inference, Not Verified Overload Events",
        fontsize=11,
        fontweight="bold",
    )
    ax.legend(loc="lower right", fontsize=9)
    fig.tight_layout()
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)

    risk_counts = pd.Series([a["risk_level"] for a in alerts]).value_counts().to_dict()
    logger.info("Model 3 complete — Risk distribution: %s", risk_counts)
    return to_json_safe(
        {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "total_transformers_assessed": len(alerts),
            "risk_distribution": risk_counts,
            "thresholds_pol01": {"LOW": "<70%", "MEDIUM": "70-<90%", "HIGH": ">=90%"},
            "artifacts": {
                "overload_alerts_json": str(json_path),
                "overload_alerts_csv": str(csv_path),
                "utilisation_plot": str(plot_path),
            },
        }
    )
