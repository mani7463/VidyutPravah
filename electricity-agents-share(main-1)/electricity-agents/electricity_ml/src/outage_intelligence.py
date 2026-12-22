"""Model 5: Outage Risk Intelligence & Supervised Viability Audit.

Purpose:
    1. Audits Outages_Faults.csv, Maintenance.csv, Field_Inspection_Records.csv,
       Weather_Daily.csv, Evidence.csv, and Complaints_500.csv BEFORE fitting
       any supervised outage classifier.
    2. Builds a strictly leak-free asset-day dataset (7-day future horizon)
       using ONLY features available before prediction date `t`.
    3. Runs an exploratory chronological diagnostic classifier ONLY to inspect
       real class imbalance and empirical metrics — explicitly refusing to
       publish calibrated outage probabilities because the dataset contains only
       17 unplanned synthetic 'Confirmed' fault events and lacks independent
       zero-outage monitoring verification.
    4. Produces the primary operational output: Evidence-Based Outage Risk
       Intelligence assigning transparent qualitative risk levels
       (LOW / MEDIUM / HIGH) while keeping Confirmed, Suspected, and
       Under-investigation events strictly separate.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from . import PROTOTYPE_DISCLAIMER
from .data_preprocessing import (
    RANDOM_SEED,
    get_project_paths,
    load_complaints,
    load_dt_telemetry_daily,
    load_evidence_table,
    load_field_inspections,
    load_maintenance,
    load_outages_faults,
    load_transformers_metadata,
    load_weather_daily,
    safe_iso,
    to_json_safe,
)
from .evaluation import compute_classification_metrics
from .evidence_engine import build_alert_record

logger = logging.getLogger(__name__)

MODEL_NAME = "EvidenceBasedOutageRiskEngine"
MODEL_VERSION = "1.0.0"
HORIZON_DAYS = 7


def _audit_outage_datasets(
    of_df: pd.DataFrame,
    mn_df: pd.DataFrame,
    ins_df: pd.DataFrame,
    wd_df: pd.DataFrame,
    ev_df: pd.DataFrame,
    cmp_df: pd.DataFrame,
) -> dict[str, Any]:
    """Perform pre-modelling audit of labels, status breakdown, and coverage."""
    confirmed_all = of_df[of_df["root_cause_status"] == "Confirmed"]
    confirmed_unplanned = confirmed_all[confirmed_all["event_type"] != "Planned maintenance"]
    confirmed_planned = confirmed_all[confirmed_all["event_type"] == "Planned maintenance"]
    suspected = of_df[of_df["root_cause_status"] == "Suspected"]
    under_inv = of_df[of_df["root_cause_status"] == "Under investigation"]

    ev_non_fixture = ev_df[~ev_df["is_scenario_fixture"]]

    return to_json_safe(
        {
            "observation_coverage": {
                "outages_min_date": safe_iso(of_df["event_date"].min()),
                "outages_max_date": safe_iso(of_df["event_date"].max()),
                "complaints_min_date": safe_iso(cmp_df["complaint_date"].min()),
                "complaints_max_date": safe_iso(cmp_df["complaint_date"].max()),
                "weather_min_date": safe_iso(wd_df["date"].min()),
                "weather_max_date": safe_iso(wd_df["date"].max()),
                "maintenance_min_date": safe_iso(mn_df["scheduled_or_actual_date"].min()),
                "maintenance_max_date": safe_iso(mn_df["scheduled_or_actual_date"].max()),
                "note": (
                    "Outages_Faults and Complaints_500 begin on 2026-09-01, whereas "
                    "DT_Telemetry_Daily and Weather_Daily begin on 2026-06-23. "
                    "Asset-day outage evaluation must restrict to 2026-09-01 onward."
                ),
            },
            "outage_event_breakdown": {
                "total_events": int(len(of_df)),
                "confirmed_total": int(len(confirmed_all)),
                "confirmed_unplanned_faults": int(len(confirmed_unplanned)),
                "confirmed_planned_maintenance": int(len(confirmed_planned)),
                "suspected": int(len(suspected)),
                "under_investigation": int(len(under_inv)),
                "event_type_counts": of_df["event_type"].value_counts().to_dict(),
                "restoration_status_counts": of_df["restoration_status"].value_counts().to_dict(),
                "transformers_with_any_event": int(of_df["transformer_no"].nunique()),
                "feeders_with_any_event": int(of_df["feeder_no"].nunique()),
            },
            "evidence_and_inspections": {
                "evidence_total_rows": int(len(ev_df)),
                "evidence_excluding_f12_fixtures": int(len(ev_non_fixture)),
                "evidence_status_counts_excluding_fixtures": (
                    ev_non_fixture["verification_status"].value_counts().to_dict()
                ),
                "field_inspections_total": int(len(ins_df)),
                "field_inspections_status_counts": ins_df["inspection_status"].value_counts().to_dict(),
            },
            "maintenance_status_counts": mn_df["maintenance_status"].value_counts().to_dict(),
            "complaints_summary": {
                "total_complaints": int(len(cmp_df)),
                "linked_to_event": int(cmp_df["linked_event_id"].notna().sum()),
                "unlinked": int(cmp_df["linked_event_id"].isna().sum()),
                "category_counts": cmp_df["complaint_category"].value_counts().to_dict(),
            },
            "supervised_viability_decision": {
                "calibrated_probability_modelling_justified": False,
                "decision": "USE EVIDENCE-BASED QUALITATIVE RISK ASSESSMENT AS PRIMARY OUTPUT",
                "reasons": [
                    f"Only {len(confirmed_unplanned)} confirmed unplanned fault events exist across 24 transformers and 113 days (all synthetic).",
                    "No independent SCADA/monitoring completeness log verifies that asset-days without records experienced zero outages.",
                    "Scenario_F12_* records are excluded as independent fixtures.",
                    "An exploratory chronological logistic diagnostic is executed strictly to report class imbalance and non-calibrated metrics.",
                ],
            },
        }
    )


def build_asset_day_dataset(
    dt_df: pd.DataFrame,
    of_df: pd.DataFrame,
    mn_df: pd.DataFrame,
    wd_df: pd.DataFrame,
    cmp_df: pd.DataFrame,
    tr_df: pd.DataFrame,
    horizon_days: int = HORIZON_DAYS,
) -> pd.DataFrame:
    """Construct a leak-free asset-day table over verified outage-coverage dates."""
    obs_start = of_df["event_date"].min().normalize()
    obs_end = of_df["event_date"].max().normalize()
    # Prediction cutoff ensures full `horizon_days` future window exists
    label_cutoff = obs_end - pd.Timedelta(days=horizon_days)

    # Regional daily weather aggregates (lagged 1 day when used as features)
    wd_daily = (
        wd_df.groupby("date")
        .agg(
            temp_mean_c=("temperature_c", "mean"),
            rain_max_mm=("rainfall_mm", "max"),
            wind_max_kmph=("wind_speed_kmph", "max"),
            lightning_any=("lightning_flag", "max"),
        )
        .reset_index()
        .sort_values("date")
    )
    wd_daily["prev_temp_mean_c"] = wd_daily["temp_mean_c"].shift(1)
    wd_daily["prev_rain_max_mm"] = wd_daily["rain_max_mm"].shift(1)
    wd_daily["prev_wind_max_kmph"] = wd_daily["wind_max_kmph"].shift(1)
    wd_daily["prev_lightning_any"] = wd_daily["lightning_any"].shift(1)

    confirmed_unplanned = of_df[
        (of_df["root_cause_status"] == "Confirmed") & (of_df["event_type"] != "Planned maintenance")
    ]
    unverified_events = of_df[of_df["root_cause_status"] != "Confirmed"]
    delayed_maint = mn_df[mn_df["maintenance_status"] == "Delayed"]
    # Fault-relevant complaint categories (exclude billing queries for outage risk signal)
    relevant_cmp_cats = {
        "No electricity",
        "Line damage",
        "Transformer concern",
        "Low voltage",
        "Power fluctuation",
        "Restoration delay",
    }
    cmp_rel = cmp_df[cmp_df["complaint_category"].isin(relevant_cmp_cats)]

    tr_lookup = tr_df.set_index("transformer_id")
    all_dates = pd.date_range(obs_start, label_cutoff, freq="D")

    # Pre-index by asset for fast exact window counts
    dt_by_t = {tid: g.sort_values("date") for tid, g in dt_df.groupby("transformer_id")}
    conf_dates_by_t = {
        tid: g["event_date"].dt.normalize().to_numpy()
        for tid, g in confirmed_unplanned.groupby("transformer_no")
    }
    unver_dates_by_t = {
        tid: g["event_date"].dt.normalize().to_numpy()
        for tid, g in unverified_events.groupby("transformer_no")
    }
    dm_dates_by_t = {
        tid: g["scheduled_or_actual_date"].dt.normalize().to_numpy()
        for tid, g in delayed_maint.groupby("transformer_no")
    }
    cmp_dates_by_t = {
        tid: g["complaint_date"].dt.normalize().to_numpy()
        for tid, g in cmp_rel.groupby("transformer_no")
    }
    wd_map = wd_daily.set_index("date")

    rows: list[dict[str, Any]] = []
    for tid in sorted(tr_lookup.index):
        t_dt = dt_by_t.get(tid)
        if t_dt is None:
            continue
        t_dt = t_dt.set_index("date")
        c_dates = conf_dates_by_t.get(tid, np.array([], dtype="datetime64[ns]"))
        u_dates = unver_dates_by_t.get(tid, np.array([], dtype="datetime64[ns]"))
        m_dates = dm_dates_by_t.get(tid, np.array([], dtype="datetime64[ns]"))
        p_dates = cmp_dates_by_t.get(tid, np.array([], dtype="datetime64[ns]"))

        install_year = int(tr_lookup.loc[tid, "installation_year"])
        cond = str(tr_lookup.loc[tid, "asset_condition"])
        cond_score = {"Good": 0, "Fair": 1, "Needs inspection": 2}.get(cond, 1)

        for d in all_dates:
            d_np = np.datetime64(d)
            past_7 = np.datetime64(d - pd.Timedelta(days=7))
            past_30 = np.datetime64(d - pd.Timedelta(days=30))
            fut_end = np.datetime64(d + pd.Timedelta(days=horizon_days))

            # Strictly past-only features: [d - window, d)
            past_conf_30d = int(((c_dates >= past_30) & (c_dates < d_np)).sum())
            past_unver_30d = int(((u_dates >= past_30) & (u_dates < d_np)).sum())
            past_delayed_maint_60d = int(
                ((m_dates >= np.datetime64(d - pd.Timedelta(days=60))) & (m_dates < d_np)).sum()
            )
            past_cmp_7d = int(((p_dates >= past_7) & (p_dates < d_np)).sum())

            # Past-only DT telemetry (strictly prior to d)
            prior_dt = t_dt.loc[: (d - pd.Timedelta(days=1))].tail(7)
            mean_util_7d = float(prior_dt["peak_utilisation_pct"].mean()) if not prior_dt.empty else np.nan
            max_util_7d = float(prior_dt["peak_utilisation_pct"].max()) if not prior_dt.empty else np.nan

            w_row = wd_map.loc[d] if d in wd_map.index else None
            # Target: confirmed unplanned fault strictly in future window (d, d + horizon_days]
            target = int(((c_dates > d_np) & (c_dates <= fut_end)).any())

            rows.append(
                {
                    "date": d,
                    "transformer_id": tid,
                    "feeder_id": str(tr_lookup.loc[tid, "feeder_id"]),
                    "asset_age_years": 2026 - install_year,
                    "condition_score": cond_score,
                    "prior_mean_util_7d": round(mean_util_7d, 2) if pd.notna(mean_util_7d) else None,
                    "prior_max_util_7d": round(max_util_7d, 2) if pd.notna(max_util_7d) else None,
                    "past_confirmed_faults_30d": past_conf_30d,
                    "past_unverified_events_30d": past_unver_30d,
                    "past_delayed_maint_60d": past_delayed_maint_60d,
                    "past_fault_complaints_7d": past_cmp_7d,
                    "prev_temp_mean_c": float(w_row["prev_temp_mean_c"]) if w_row is not None and pd.notna(w_row["prev_temp_mean_c"]) else None,
                    "prev_rain_max_mm": float(w_row["prev_rain_max_mm"]) if w_row is not None and pd.notna(w_row["prev_rain_max_mm"]) else None,
                    "prev_wind_max_kmph": float(w_row["prev_wind_max_kmph"]) if w_row is not None and pd.notna(w_row["prev_wind_max_kmph"]) else None,
                    "prev_lightning_any": int(w_row["prev_lightning_any"]) if w_row is not None and pd.notna(w_row["prev_lightning_any"]) else 0,
                    "target_confirmed_unplanned_7d": target,
                }
            )

    return pd.DataFrame(rows)


def _run_exploratory_diagnostic(asset_day_df: pd.DataFrame) -> dict[str, Any]:
    """Run a non-calibrated chronological diagnostic classifier to expose label sparsity."""
    feat_cols = [
        "asset_age_years",
        "condition_score",
        "prior_mean_util_7d",
        "prior_max_util_7d",
        "past_confirmed_faults_30d",
        "past_unverified_events_30d",
        "past_delayed_maint_60d",
        "past_fault_complaints_7d",
        "prev_temp_mean_c",
        "prev_rain_max_mm",
        "prev_wind_max_kmph",
        "prev_lightning_any",
    ]
    df = asset_day_df.dropna(subset=feat_cols).sort_values("date").reset_index(drop=True)
    max_date = df["date"].max()
    cutoff = max_date - pd.Timedelta(days=27)  # final 28 days of eligible horizon
    train_df = df[df["date"] < cutoff]
    test_df = df[df["date"] >= cutoff]

    y_train = train_df["target_confirmed_unplanned_7d"].to_numpy(dtype=int)
    y_test = test_df["target_confirmed_unplanned_7d"].to_numpy(dtype=int)

    if len(np.unique(y_train)) < 2 or len(np.unique(y_test)) < 2:
        return {
            "status": "SKIPPED_INSUFFICIENT_CLASSES",
            "reason": "Train or test chronological window lacks both positive and negative examples.",
        }

    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(class_weight="balanced", random_state=RANDOM_SEED, max_iter=500)),
        ]
    )
    pipe.fit(train_df[feat_cols], y_train)
    y_pred = pipe.predict(test_df[feat_cols])
    y_prob = pipe.predict_proba(test_df[feat_cols])[:, 1]
    metrics = compute_classification_metrics(y_test, y_pred, y_prob=y_prob)

    return to_json_safe(
        {
            "status": "EXPLORATORY_DIAGNOSTIC_ONLY_NOT_CALIBRATED",
            "warning": (
                "Do NOT interpret these probabilities as calibrated real-world outage risks. "
                "Labels originate from 17 synthetic confirmed unplanned faults without "
                "independent zero-outage monitoring verification."
            ),
            "horizon_days": HORIZON_DAYS,
            "train_rows": int(len(train_df)),
            "train_positive_asset_days": int(y_train.sum()),
            "test_rows": int(len(test_df)),
            "test_positive_asset_days": int(y_test.sum()),
            "split_cutoff": cutoff.isoformat(),
            "metrics": metrics,
        }
    )


def run_outage_intelligence(
    *,
    data_dir: Optional[Path | str] = None,
    base_dir: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Run Model 5 audit, asset-day diagnostic, and evidence-based qualitative outage risk assessment."""
    paths = get_project_paths(base_dir)
    of_df = load_outages_faults(data_dir)
    mn_df = load_maintenance(data_dir)
    ins_df = load_field_inspections(data_dir)
    wd_df = load_weather_daily(data_dir)
    ev_df = load_evidence_table(data_dir)
    cmp_df = load_complaints(data_dir)
    tr_df = load_transformers_metadata(data_dir)
    dt_df = load_dt_telemetry_daily(data_dir)

    # 1. Pre-modelling audit
    audit = _audit_outage_datasets(of_df, mn_df, ins_df, wd_df, ev_df, cmp_df)

    # 2. Leak-free asset-day dataset & exploratory diagnostic
    asset_day_df = build_asset_day_dataset(dt_df, of_df, mn_df, wd_df, cmp_df, tr_df, horizon_days=HORIZON_DAYS)
    asset_day_path = paths["evidence_reports"] / "outage_asset_day_dataset.csv"
    asset_day_df.to_csv(asset_day_path, index=False)

    diagnostic = _run_exploratory_diagnostic(asset_day_df)
    audit["exploratory_supervised_diagnostic"] = diagnostic

    audit_path = paths["evidence_reports"] / "outage_data_audit.json"
    with audit_path.open("w", encoding="utf-8") as fh:
        json.dump(to_json_safe(audit), fh, indent=2)

    # 3. Primary output: Evidence-Based Qualitative Outage Risk Intelligence (as of cutoff date)
    cutoff_date = dt_df["date"].max().normalize()
    recent_30d = cutoff_date - pd.Timedelta(days=29)
    recent_14d = cutoff_date - pd.Timedelta(days=13)

    # Regional severe weather context over recent 14 days
    wd_recent = wd_df[wd_df["date"] >= recent_14d]
    lightning_days_recent = int(wd_recent[wd_recent["lightning_flag"] == 1]["date"].nunique())
    heavy_rain_days_recent = int(wd_recent[wd_recent["rainfall_mm"] >= 10.0]["date"].nunique())
    high_wind_days_recent = int(wd_recent[wd_recent["wind_speed_kmph"] >= 25.0]["date"].nunique())
    high_temp_days_recent = int(wd_recent[wd_recent["temperature_c"] >= 35.0]["date"].nunique())

    fault_relevant_cats = {
        "No electricity",
        "Line damage",
        "Transformer concern",
        "Low voltage",
        "Power fluctuation",
        "Restoration delay",
    }

    risk_assessments: list[dict[str, Any]] = []
    for _, tr_row in tr_df.sort_values("transformer_id").iterrows():
        tid = str(tr_row["transformer_id"])
        fid = str(tr_row["feeder_id"])
        asset_cond = str(tr_row["asset_condition"])

        # Keep Confirmed, Suspected, and Under investigation STRICTLY SEPARATE
        t_events = of_df[of_df["transformer_no"] == tid].sort_values("event_date", ascending=False)
        confirmed_evts = t_events[
            (t_events["root_cause_status"] == "Confirmed") & (t_events["event_type"] != "Planned maintenance")
        ]
        planned_evts = t_events[t_events["event_type"] == "Planned maintenance"]
        suspected_evts = t_events[t_events["root_cause_status"] == "Suspected"]
        under_inv_evts = t_events[t_events["root_cause_status"] == "Under investigation"]

        t_maint = mn_df[mn_df["transformer_no"] == tid].sort_values("scheduled_or_actual_date", ascending=False)
        delayed_maint = t_maint[t_maint["maintenance_status"] == "Delayed"]

        t_insp = ins_df[ins_df["asset_id"] == tid].sort_values("recorded_at_ist", ascending=False)
        pending_insp = t_insp[
            t_insp["inspection_status"].str.contains("unverified|requested", case=False, na=False)
            | t_insp["supervisor_approval_status"].str.contains("pending", case=False, na=False)
        ]

        # Candidate complaint clusters strictly requiring joint asset + recent time window (POL02)
        t_cmp_recent = cmp_df[
            (cmp_df["transformer_no"] == tid)
            & (cmp_df["complaint_date"] >= recent_30d)
            & (cmp_df["complaint_category"].isin(fault_relevant_cats))
        ].sort_values("complaint_date", ascending=False)

        # Transparent, additive qualitative indicator count (NO fake probability!)
        indicators: list[str] = []
        score = 0

        if len(confirmed_evts) > 0:
            score += 2
            indicators.append(
                f"{len(confirmed_evts)} confirmed unplanned simulated fault event(s) on record."
            )
        if len(suspected_evts) > 0:
            score += 1
            indicators.append(
                f"{len(suspected_evts)} suspected event(s) — NOT confirmed faults."
            )
        if len(under_inv_evts) > 0:
            score += 1
            indicators.append(
                f"{len(under_inv_evts)} event(s) still under investigation."
            )
        if len(delayed_maint) > 0:
            score += 2
            indicators.append(
                f"{len(delayed_maint)} delayed maintenance record(s) in Maintenance.csv."
            )
        if len(pending_insp) > 0:
            score += 2
            indicators.append(
                f"{len(pending_insp)} pending/unverified field inspection request(s)."
            )
        if asset_cond == "Needs inspection":
            score += 1
            indicators.append("Asset registry condition is 'Needs inspection'.")
        if len(t_cmp_recent) >= 2:
            score += 2
            indicators.append(
                f"Candidate complaint cluster: {len(t_cmp_recent)} fault-related complaints on this exact transformer in last 30 days (POL02 joint time+asset rule)."
            )
        elif len(t_cmp_recent) == 1:
            score += 1
            indicators.append(
                "1 fault-related complaint on this transformer in last 30 days (isolated; not a cluster)."
            )

        # Qualitative weather context (informational; does not alone force HIGH)
        if (lightning_days_recent + heavy_rain_days_recent + high_wind_days_recent) >= 3:
            indicators.append(
                f"Recent 14d regional weather context: {lightning_days_recent} lightning, "
                f"{heavy_rain_days_recent} heavy rain (>=10mm), {high_wind_days_recent} high-wind (>=25 km/h) days."
            )

        if score >= 5:
            qual_risk = "HIGH"
        elif score >= 3:
            qual_risk = "MEDIUM"
        else:
            qual_risk = "LOW"

        ev_ids = [f"EV-TRF-{tid}"]
        ev_ids.extend([f"EV-{r['event_id']}" for _, r in t_events.head(4).iterrows()])
        ev_ids.extend([f"EV-{r['maintenance_id']}" for _, r in delayed_maint.head(2).iterrows()])
        ev_ids.extend([f"EV-{r['inspection_id']}" for _, r in t_insp.head(2).iterrows()])
        ev_ids.extend([f"EV-{r['complaint_id']}" for _, r in t_cmp_recent.head(3).iterrows()])

        risk_assessments.append(
            build_alert_record(
                alert_id=f"OUT-RISK-{cutoff_date.strftime('%Y%m%d')}-{tid}",
                asset_id=tid,
                prediction_timestamp=f"{cutoff_date.strftime('%Y-%m-%d')}T15:00:00+05:30",
                prediction_result={
                    "assessment_mode": "EVIDENCE-BASED QUALITATIVE RISK (NO CALIBRATED PROBABILITY)",
                    "qualitative_risk_level": qual_risk,
                    "indicator_score_internal": score,
                    "confirmed_unplanned_faults": int(len(confirmed_evts)),
                    "planned_maintenance_events": int(len(planned_evts)),
                    "suspected_events": int(len(suspected_evts)),
                    "under_investigation_events": int(len(under_inv_evts)),
                    "delayed_maintenance_count": int(len(delayed_maint)),
                    "pending_inspections_count": int(len(pending_insp)),
                    "recent_30d_fault_complaints": int(len(t_cmp_recent)),
                    "complaint_cluster_candidate": bool(len(t_cmp_recent) >= 2),
                },
                risk_level=qual_risk,
                model_name=MODEL_NAME,
                model_version=MODEL_VERSION,
                supporting_evidence_ids=ev_ids,
                original_source_table="Outages_Faults.csv; Maintenance.csv; Field_Inspection_Records.csv; Complaints_500.csv; Weather_Daily.csv",
                original_source_record_id=tid,
                evidence_date=cutoff_date.strftime("%Y-%m-%d"),
                verification_status="SIMULATED",
                explanation=(
                    " | ".join(indicators)
                    if indicators
                    else "No recent confirmed/suspected faults, delayed maintenance, pending inspections, or complaint clusters found."
                ),
                recommended_investigation=(
                    "Prioritise supervisor-approved field inspection and close pending verifications before escalating any unverified event."
                    if qual_risk == "HIGH"
                    else (
                        "Monitor asset alongside upcoming maintenance schedule and verify any unconfirmed event records."
                        if qual_risk == "MEDIUM"
                        else "Maintain routine inspection schedule."
                    )
                ),
                uncertainty_or_limitations=(
                    "SIMULATED DEMONSTRATION: Qualitative triage only. Calibrated outage probabilities are intentionally "
                    "withheld because only 17 synthetic confirmed unplanned faults exist without verified zero-outage monitoring coverage. "
                    "Confirmed, suspected, and under-investigation events are kept strictly separate."
                ),
                extra={
                    "feeder_id": fid,
                    "asset_condition": asset_cond,
                    "confirmed_event_ids": [str(x) for x in confirmed_evts["event_id"].tolist()],
                    "suspected_event_ids": [str(x) for x in suspected_evts["event_id"].tolist()],
                    "under_investigation_event_ids": [str(x) for x in under_inv_evts["event_id"].tolist()],
                    "delayed_maintenance_ids": [str(x) for x in delayed_maint["maintenance_id"].tolist()],
                    "pending_inspection_ids": [str(x) for x in pending_insp["inspection_id"].tolist()],
                    "recent_complaint_ids": [str(x) for x in t_cmp_recent["complaint_id"].head(5).tolist()],
                },
            )
        )

    # Sort highest qualitative risk first
    rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    risk_assessments.sort(key=lambda r: (rank.get(r["risk_level"], 3), -r["prediction_result"]["indicator_score_internal"], r["asset_id"]))

    json_path = paths["alerts"] / "outage_risks.json"
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(
            to_json_safe(
                {
                    "disclaimer": PROTOTYPE_DISCLAIMER,
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                    "assessment_mode": "EVIDENCE-BASED QUALITATIVE RISK (NO CALIBRATED PROBABILITY)",
                    "cutoff_date": cutoff_date.strftime("%Y-%m-%d"),
                    "recent_14d_weather_context": {
                        "lightning_days": lightning_days_recent,
                        "heavy_rain_days_ge_10mm": heavy_rain_days_recent,
                        "high_wind_days_ge_25kmph": high_wind_days_recent,
                        "high_temp_days_ge_35c": high_temp_days_recent,
                    },
                    "risk_distribution": pd.Series([r["risk_level"] for r in risk_assessments]).value_counts().to_dict(),
                    "assessments": risk_assessments,
                }
            ),
            fh,
            indent=2,
        )

    # Visualization: Outage status breakdown + qualitative asset risk distribution
    plot_path = paths["graphs"] / "outage_risk_overview.png"
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5))

    status_counts = of_df["root_cause_status"].value_counts()
    axes[0].bar(status_counts.index, status_counts.values, color=["#dd6b20", "#d69e2e", "#2b6cb0"])
    axes[0].set_title("Outages_Faults.csv by Root Cause Status\n(Total = 88; Only 17 Unplanned Confirmed)")
    axes[0].set_ylabel("Event Count")
    axes[0].tick_params(axis="x", rotation=15)

    qual_counts = pd.Series([r["risk_level"] for r in risk_assessments]).value_counts().reindex(["HIGH", "MEDIUM", "LOW"], fill_value=0)
    axes[1].bar(qual_counts.index, qual_counts.values, color=["#c53030", "#d69e2e", "#2f855a"])
    axes[1].set_title("Evidence-Based Qualitative Outage Risk\n(24 Transformers — No Calibrated Probabilities)")
    axes[1].set_ylabel("Transformer Count")

    fig.suptitle(
        "Model 5 — Outage Risk Intelligence & Label Verification Breakdown\n"
        "SIMULATED PROTOTYPE DATA — Confirmed, Suspected & Under-Investigation Kept Separate",
        fontsize=11,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.91])
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)

    risk_dist = pd.Series([r["risk_level"] for r in risk_assessments]).value_counts().to_dict()
    logger.info("Model 5 complete — Qualitative risk distribution: %s", risk_dist)
    return to_json_safe(
        {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "calibrated_probability_modelling_justified": False,
            "risk_distribution": risk_dist,
            "audit_summary": audit["outage_event_breakdown"],
            "exploratory_diagnostic": diagnostic,
            "artifacts": {
                "outage_risks_json": str(json_path),
                "outage_data_audit_json": str(audit_path),
                "asset_day_dataset_csv": str(asset_day_path),
                "overview_plot": str(plot_path),
            },
        }
    )
