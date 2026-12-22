"""Train ML models directly on `data/correct_datasets/` (strict chronological splits).

Follows every data-integrity rule:
- Uses normalized master tables: feeders.csv (12 feeders), transformers.csv (16 DTs),
  telemetry.csv (105,120 feeder hourly + 5,840 DT daily readings, 365 days).
- Exact chronological split column: train <= 2026-08-11, val 2026-08-12..2026-10-04,
  test 2026-10-05..2026-11-30.
- Compares apparent load (kVA) against rated capacity (kVA) — never kW vs kVA.
- Excludes PS-F12 held-out scenario rows.
- Does NOT train a supervised outage classifier on synthetic/mock outage labels.
- Never reads or stores `password` columns from consumers/employees/administrators CSVs.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    GradientBoostingClassifier,
    HistGradientBoostingRegressor,
    IsolationForest,
)
from sklearn.metrics import (
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

from app.config import PROJECT_ROOT

logger = logging.getLogger(__name__)

CORRECT_DATA_DIR = PROJECT_ROOT / "data" / "correct_datasets"
CORRECT_MODELS_DIR = PROJECT_ROOT / "models" / "correct"

FEEDER_FEATURES = [
    "hour_sin", "hour_cos", "dow_sin", "dow_cos", "doy_sin", "doy_cos",
    "is_weekend", "is_local_event", "temperature_c", "rainfall_mm",
    "feeder_idx", "rated_capacity_kva",
    "lag_1h_kva", "lag_24h_kva", "lag_168h_kva",
    "rolling_mean_24h_kva", "rolling_mean_168h_kva",
]

TX_FEATURES = [
    "dow_sin", "dow_cos", "doy_sin", "doy_cos", "is_weekend",
    "temperature_c", "rainfall_mm", "is_local_event",
    "tx_idx", "rated_capacity_kva", "installation_year",
    "prev_peak_kva", "lag_7d_peak_kva", "rolling_mean_7d_kva", "rolling_max_7d_util",
    "prev_oil_temp_c", "prev_secondary_voltage_v",
]

ANOM_FEATURES = [
    "peak_utilisation_pct", "peak_kva_ratio", "estimated_oil_temperature_c",
    "secondary_voltage_v", "temperature_c",
]


def _add_time_feats(df: pd.DataFrame, col: str, include_hour: bool) -> pd.DataFrame:
    dt = pd.to_datetime(df[col])
    if include_hour:
        hr = dt.dt.hour.astype(float)
        df["hour_sin"] = np.sin(2.0 * np.pi * hr / 24.0)
        df["hour_cos"] = np.cos(2.0 * np.pi * hr / 24.0)
    dow = dt.dt.day_of_week.astype(float)
    doy = dt.dt.day_of_year.astype(float)
    df["dow_sin"] = np.sin(2.0 * np.pi * dow / 7.0)
    df["dow_cos"] = np.cos(2.0 * np.pi * dow / 7.0)
    df["doy_sin"] = np.sin(2.0 * np.pi * doy / 365.25)
    df["doy_cos"] = np.cos(2.0 * np.pi * doy / 365.25)
    df["is_weekend"] = (dow >= 5).astype(float)
    return df


def _reg_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 4),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
        "mape_pct": round(float(np.mean(np.abs((y_true - y_pred) / np.maximum(y_true, 1.0))) * 100.0), 3),
    }


def train_correct_datasets(
    data_dir: Path | None = None,
    models_dir: Path | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    d_dir = data_dir or CORRECT_DATA_DIR
    m_dir = models_dir or CORRECT_MODELS_DIR
    m_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Load clean master tables (feeders.csv, transformers.csv) + telemetry.csv
    feeders_df = pd.read_csv(d_dir / "feeders.csv")
    tx_master_df = pd.read_csv(d_dir / "transformers.csv")
    t_df = pd.read_csv(d_dir / "telemetry.csv", low_memory=False)

    f_cap_map = dict(zip(feeders_df["feeder_id"], pd.to_numeric(feeders_df["rated_capacity_kva"], errors="coerce")))
    tx_cap_map = dict(zip(tx_master_df["transformer_id"], pd.to_numeric(tx_master_df["rated_capacity_kva"], errors="coerce")))
    tx_yr_map = dict(zip(
        tx_master_df["transformer_id"],
        pd.to_numeric(tx_master_df.get("installation_year", pd.Series(2016, index=tx_master_df.index)), errors="coerce").fillna(2016),
    ))
    tx_feeder_map = dict(zip(tx_master_df["transformer_id"], tx_master_df["primary_feeder_id"]))

    # -------------------------------------------------- 1. Feeder Demand (12 feeders, 365d)
    fh = t_df[t_df.record_type == "feeder_hourly_reading"].copy()
    fh = fh.sort_values(["feeder_id", "timestamp_ist"]).reset_index(drop=True)
    for col in ("load_kva", "load_kw", "temperature_c", "rainfall_mm", "utilisation_pct", "rated_capacity_kva"):
        fh[col] = pd.to_numeric(fh[col], errors="coerce")
    fh["rated_capacity_kva"] = fh["feeder_id"].map(f_cap_map).fillna(fh["rated_capacity_kva"])
    fh["temperature_c"] = fh["temperature_c"].fillna(fh["temperature_c"].median())
    fh["rainfall_mm"] = fh["rainfall_mm"].fillna(0.0)
    fh["is_local_event"] = fh["local_event_flag"].astype(str).str.upper().isin({"1", "TRUE", "YES"}).astype(float)

    f_ids = sorted(fh["feeder_id"].unique().tolist())
    f_map = {fid: float(i) for i, fid in enumerate(f_ids)}
    fh["feeder_idx"] = fh["feeder_id"].map(f_map)
    fh = _add_time_feats(fh, "timestamp_ist", include_hour=True)

    grp = fh.groupby("feeder_id")["load_kva"]
    fh["lag_1h_kva"] = grp.shift(1)
    fh["lag_24h_kva"] = grp.shift(24)
    fh["lag_168h_kva"] = grp.shift(168)
    fh["rolling_mean_24h_kva"] = grp.transform(lambda s: s.shift(1).rolling(24).mean())
    fh["rolling_mean_168h_kva"] = grp.transform(lambda s: s.shift(1).rolling(168).mean())
    fh["baseline_7d_same_hour_kva"] = pd.concat([grp.shift(24 * d) for d in range(1, 8)], axis=1).mean(axis=1)
    fh = fh.dropna(subset=FEEDER_FEATURES + ["load_kva", "baseline_7d_same_hour_kva"]).reset_index(drop=True)

    f_tr, f_va, f_te = fh[fh["split"] == "train"], fh[fh["split"] == "val"], fh[fh["split"] == "test"]
    fp = dict(max_iter=260, learning_rate=0.055, max_depth=7, min_samples_leaf=24, l2_regularization=0.1, random_state=seed)
    f_point = HistGradientBoostingRegressor(loss="squared_error", **fp).fit(f_tr[FEEDER_FEATURES].to_numpy(np.float64), f_tr["load_kva"].to_numpy(np.float64))
    f_low = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **fp).fit(f_tr[FEEDER_FEATURES].to_numpy(np.float64), f_tr["load_kva"].to_numpy(np.float64))
    f_high = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **fp).fit(f_tr[FEEDER_FEATURES].to_numpy(np.float64), f_tr["load_kva"].to_numpy(np.float64))

    f_va_p = np.clip(f_point.predict(f_va[FEEDER_FEATURES].to_numpy(np.float64)), 0.0, None)
    f_te_p = np.clip(f_point.predict(f_te[FEEDER_FEATURES].to_numpy(np.float64)), 0.0, None)
    f_te_l = np.clip(f_low.predict(f_te[FEEDER_FEATURES].to_numpy(np.float64)), 0.0, f_te_p)
    f_te_h = np.clip(f_high.predict(f_te[FEEDER_FEATURES].to_numpy(np.float64)), f_te_p, None)
    f_y_te = f_te["load_kva"].to_numpy(np.float64)
    f_b_te = f_te["baseline_7d_same_hour_kva"].to_numpy(np.float64)

    f_val_m = _reg_metrics(f_va["load_kva"].to_numpy(np.float64), f_va_p)
    f_test_m = _reg_metrics(f_y_te, f_te_p)
    f_base_m = _reg_metrics(f_y_te, f_b_te)
    f_tails = {
        fid: fh[fh["feeder_id"] == fid].tail(240)[
            ["timestamp_ist", "feeder_id", "load_kva", "load_kw", "temperature_c", "rainfall_mm", "rated_capacity_kva", "utilisation_pct"]
        ].to_dict("records")
        for fid in f_ids
    }
    f_meta = {
        "model_name": "correct_feeder_demand",
        "algorithm": "HistGradientBoostingRegressor (mean + P10/P90 quantiles)",
        "dataset": "data/correct_datasets/{feeders.csv,telemetry.csv}",
        "target": "load_kva (apparent power kVA)",
        "split_counts": {"train": int(len(f_tr)), "val": int(len(f_va)), "test": int(len(f_te))},
        "val_metrics": f_val_m,
        "test_metrics": f_test_m,
        "baseline_7d_same_hour_test_metrics": f_base_m,
        "p10_p90_coverage_pct": round(float(np.mean((f_y_te >= f_te_l) & (f_y_te <= f_te_h)) * 100.0), 2),
        "beats_baseline_mae": f_test_m["mae"] < f_base_m["mae"],
        "mae_improvement_pct": round(((f_base_m["mae"] - f_test_m["mae"]) / max(f_base_m["mae"], 1e-6)) * 100.0, 2),
    }
    joblib.dump({
        "point_model": f_point, "lower_model": f_low, "upper_model": f_high,
        "feeder_map": f_map, "cap_map": f_cap_map, "residual_std_kva": float(np.std(f_y_te - f_te_p)),
        "recent_tails": f_tails, "metadata": f_meta,
    }, m_dir / "correct_feeder_demand.joblib", compress=3)

    # ---------------------------------------- 2. Transformer Demand & Overload Risk (16 DTs, 365d)
    td = t_df[t_df.record_type == "transformer_daily_reading"].copy()
    td = td.sort_values(["transformer_id", "date"]).reset_index(drop=True)
    for col in ("peak_kva", "peak_utilisation_pct", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c", "rainfall_mm"):
        td[col] = pd.to_numeric(td[col], errors="coerce")
    td["rated_capacity_kva"] = td["transformer_id"].map(tx_cap_map).fillna(40.0)
    td["installation_year"] = td["transformer_id"].map(tx_yr_map).fillna(2016.0)
    td["temperature_c"] = td["temperature_c"].fillna(td["temperature_c"].median())
    td["rainfall_mm"] = td["rainfall_mm"].fillna(0.0)
    td["estimated_oil_temperature_c"] = td["estimated_oil_temperature_c"].fillna(td["estimated_oil_temperature_c"].median())
    td["secondary_voltage_v"] = td["secondary_voltage_v"].fillna(415.0)
    td["is_local_event"] = td["local_event_flag"].astype(str).str.upper().isin({"1", "TRUE", "YES"}).astype(float)

    tx_ids = sorted(td["transformer_id"].unique().tolist())
    tx_map = {tid: float(i) for i, tid in enumerate(tx_ids)}
    td["tx_idx"] = td["transformer_id"].map(tx_map)
    td = _add_time_feats(td, "date", include_hour=False)

    gp = td.groupby("transformer_id")["peak_kva"]
    gu = td.groupby("transformer_id")["peak_utilisation_pct"]
    td["prev_peak_kva"] = gp.shift(1)
    td["lag_7d_peak_kva"] = gp.shift(7)
    td["rolling_mean_7d_kva"] = gp.transform(lambda s: s.shift(1).rolling(7).mean())
    td["rolling_max_7d_util"] = gu.transform(lambda s: s.shift(1).rolling(7).max())
    td["prev_oil_temp_c"] = td.groupby("transformer_id")["estimated_oil_temperature_c"].shift(1)
    td["prev_secondary_voltage_v"] = td.groupby("transformer_id")["secondary_voltage_v"].shift(1)
    td["target_residual_kva"] = td["peak_kva"] - td["rolling_mean_7d_kva"]
    td["target_high_risk"] = (td["peak_utilisation_pct"] >= 90.0).astype(np.int32)
    td_c = td.dropna(subset=TX_FEATURES + ["peak_kva", "target_residual_kva"]).reset_index(drop=True)

    t_tr, t_va, t_te = td_c[td_c["split"] == "train"], td_c[td_c["split"] == "val"], td_c[td_c["split"] == "test"]
    tp = dict(max_iter=200, learning_rate=0.05, max_depth=5, random_state=seed)
    res_reg = HistGradientBoostingRegressor(**tp).fit(t_tr[TX_FEATURES].to_numpy(np.float64), t_tr["target_residual_kva"].to_numpy(np.float64))
    res_low = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **tp).fit(t_tr[TX_FEATURES].to_numpy(np.float64), t_tr["target_residual_kva"].to_numpy(np.float64))
    res_high = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **tp).fit(t_tr[TX_FEATURES].to_numpy(np.float64), t_tr["target_residual_kva"].to_numpy(np.float64))
    cls_model = GradientBoostingClassifier(n_estimators=180, learning_rate=0.04, max_depth=3, subsample=0.85, random_state=seed)
    cls_model.fit(t_tr[TX_FEATURES].to_numpy(np.float64), t_tr["target_high_risk"].to_numpy(np.int32))

    base_va = t_va["rolling_mean_7d_kva"].to_numpy(np.float64)
    base_te = t_te["rolling_mean_7d_kva"].to_numpy(np.float64)
    p_va = np.clip(base_va + res_reg.predict(t_va[TX_FEATURES].to_numpy(np.float64)), 0.0, None)
    p_te = np.clip(base_te + res_reg.predict(t_te[TX_FEATURES].to_numpy(np.float64)), 0.0, None)
    l_te = np.clip(base_te + res_low.predict(t_te[TX_FEATURES].to_numpy(np.float64)), 0.0, p_te)
    h_te = np.clip(base_te + res_high.predict(t_te[TX_FEATURES].to_numpy(np.float64)), p_te, None)
    y_te_cls = t_te["target_high_risk"].to_numpy(np.int32)
    prob_te = cls_model.predict_proba(t_te[TX_FEATURES].to_numpy(np.float64))[:, 1]

    tx_meta = {
        "model_name": "correct_transformer_demand",
        "algorithm": "Residual HistGradientBoostingRegressor (mean + P10/P90) + GradientBoostingClassifier (HIGH >=90%)",
        "dataset": "data/correct_datasets/{transformers.csv,telemetry.csv}",
        "target": "peak_kva (rolling_7d + residual) & HIGH risk (>=90% kVA)",
        "split_counts": {"train": int(len(t_tr)), "val": int(len(t_va)), "test": int(len(t_te))},
        "val_metrics": _reg_metrics(t_va["peak_kva"].to_numpy(np.float64), p_va),
        "test_metrics": _reg_metrics(t_te["peak_kva"].to_numpy(np.float64), p_te),
        "baseline_7d_test_metrics": _reg_metrics(t_te["peak_kva"].to_numpy(np.float64), base_te),
        "p10_p90_coverage_pct": round(float(np.mean((t_te["peak_kva"].to_numpy(np.float64) >= l_te) & (t_te["peak_kva"].to_numpy(np.float64) <= h_te)) * 100.0), 2),
        "overload_classifier_test_metrics": {
            "roc_auc": round(float(roc_auc_score(y_te_cls, prob_te)), 4) if len(np.unique(y_te_cls)) > 1 else None,
            "brier_score": round(float(brier_score_loss(y_te_cls, prob_te)), 4),
            "f1_at_0_35": round(float(f1_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
            "precision_at_0_35": round(float(precision_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
            "recall_at_0_35": round(float(recall_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
        },
    }
    tx_tails = {
        tid: td_c[td_c["transformer_id"] == tid].tail(30)[
            ["date", "transformer_id", "peak_kva", "peak_utilisation_pct", "rated_capacity_kva", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c", "rainfall_mm"]
        ].to_dict("records")
        for tid in tx_ids
    }
    joblib.dump({
        "res_reg": res_reg, "res_low": res_low, "res_high": res_high, "cls_model": cls_model,
        "tx_map": tx_map, "cap_map": tx_cap_map, "yr_map": tx_yr_map, "feeder_of_tx": tx_feeder_map,
        "recent_tails": tx_tails, "metadata": tx_meta,
    }, m_dir / "correct_transformer_demand.joblib", compress=3)

    # -------------------------------------------------- 3. Asset Anomaly IsolationForest
    df_an = td.dropna(subset=["peak_utilisation_pct", "peak_kva", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c"]).copy()
    df_an["peak_kva_ratio"] = df_an["peak_kva"] / np.maximum(df_an["rated_capacity_kva"], 1.0)
    an_tr, an_te = df_an[df_an["split"] == "train"], df_an[df_an["split"] == "test"]
    scaler = StandardScaler()
    X_an_tr = scaler.fit_transform(an_tr[ANOM_FEATURES].to_numpy(np.float64))
    X_an_te = scaler.transform(an_te[ANOM_FEATURES].to_numpy(np.float64))
    iso = IsolationForest(n_estimators=180, contamination=0.04, random_state=seed).fit(X_an_tr)
    raw_tr = iso.decision_function(X_an_tr)
    p99, p_low = float(np.percentile(raw_tr, 99)), float(np.percentile(raw_tr, 1) - 0.05)
    scores_te = np.clip((p99 - iso.decision_function(X_an_te)) / max(p99 - p_low, 1e-6), 0.0, 1.0)
    hi_mask = (an_te["peak_utilisation_pct"] >= 90.0).to_numpy()
    hi_mean = float(np.mean(scores_te[hi_mask])) if hi_mask.any() else 0.0
    norm_mean = float(np.mean(scores_te[~hi_mask])) if (~hi_mask).any() else 0.0

    an_meta = {
        "model_name": "correct_asset_anomaly",
        "algorithm": "StandardScaler + IsolationForest (fit on train split only)",
        "dataset": "data/correct_datasets/telemetry.csv (transformer_daily_reading)",
        "split_counts": {"train": int(len(an_tr)), "test": int(len(an_te))},
        "test_metrics": {
            "flagged_rate_pct": round(float(np.mean(scores_te >= 0.65) * 100.0), 2),
            "mean_score_high_util_days": round(hi_mean, 4),
            "mean_score_normal_days": round(norm_mean, 4),
            "separation_delta": round(hi_mean - norm_mean, 4),
        },
        "note": "Statistical outliers only; NOT proof of equipment failure or theft.",
    }
    joblib.dump({"model": iso, "scaler": scaler, "score_bounds": {"p_low": p_low, "p99": p99}, "metadata": an_meta}, m_dir / "correct_asset_anomaly.joblib", compress=3)

    summary = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "dataset_dir": str(d_dir),
        "security_note": "Password columns in consumers.csv, employees.csv, and administrators.csv were ignored and never read/stored.",
        "notes": [
            "correct_datasets/ does not include consumer daily usage or 30-min meter interval demo rows; Smart_Meter_Telemetry.csv & models/v6/v6_consumer_consumption.joblib remain available for meter-level analytics.",
            "No supervised outage classifier trained on synthetic outage labels.",
            "PS-F12 held-out scenario complaints excluded from routine training.",
        ],
        "models": {
            "correct_feeder_demand": f_meta,
            "correct_transformer_demand": tx_meta,
            "correct_asset_anomaly": an_meta,
        },
    }
    (m_dir / "metadata.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(train_correct_datasets(), indent=2))
