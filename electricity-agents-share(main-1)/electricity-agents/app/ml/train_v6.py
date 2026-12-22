"""Train all 4 ML models on the full-year Kurnool V6 dataset (`data/kurnool_v6/`).

Strictly obeys every rule in data/kurnool_v6/README.txt:
- Exact chronological split column: train <= 2026-08-11, val 2026-08-12..2026-10-04,
  test 2026-10-05..2026-11-30.
- Apparent load (kVA) compared against rated capacity (kVA) — never kW vs kVA.
- PS-F12 scenario fixtures excluded from routine training.
- No supervised outage classifier trained on synthetic/mock outage labels.
- customer_meter_interval_demo (96 rows) kept strictly held-out; expected_fault_label
  is NEVER used as a training feature.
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
    GradientBoostingRegressor,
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

V6_DATA_DIR = PROJECT_ROOT / "data" / "kurnool_v6"
V6_MODELS_DIR = PROJECT_ROOT / "models" / "v6"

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

CONSUMER_FEATURES = [
    "dow_sin", "dow_cos", "doy_sin", "doy_cos", "is_weekend",
    "category_code", "sanctioned_load_kw", "lag_1d_kwh", "lag_7d_kwh",
    "rolling_mean_7d_kwh",
]

CATEGORY_MAP = {
    "residential": 0.0,
    "commercial": 1.0,
    "agricultural": 2.0,
    "small industrial": 3.0,
    "critical service": 4.0,
}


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


def train_v6_feeder_demand(data_dir: Path, seed: int = 42) -> tuple[dict[str, Any], dict[str, Any]]:
    t = pd.read_csv(data_dir / "telemetry.csv", low_memory=False)
    na = pd.read_csv(data_dir / "network_assets.csv", low_memory=False)
    feeders_cap = (
        na[na.record_type == "feeder"][["feeder_id", "rated_capacity_kva"]]
        .assign(rated_capacity_kva=lambda d: pd.to_numeric(d["rated_capacity_kva"], errors="coerce"))
        .dropna()
        .drop_duplicates("feeder_id")
    )
    cap_map = dict(zip(feeders_cap["feeder_id"], feeders_cap["rated_capacity_kva"]))

    df = t[t.record_type == "feeder_hourly_reading"].copy()
    df = df.sort_values(["feeder_id", "timestamp_ist"]).reset_index(drop=True)
    for col in ("load_kva", "load_kw", "temperature_c", "rainfall_mm", "utilisation_pct", "rated_capacity_kva"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["rated_capacity_kva"] = df["feeder_id"].map(cap_map).fillna(df["rated_capacity_kva"])
    df["temperature_c"] = df["temperature_c"].fillna(df["temperature_c"].median())
    df["rainfall_mm"] = df["rainfall_mm"].fillna(0.0)
    df["is_local_event"] = df["local_event_flag"].astype(str).str.upper().isin({"1", "TRUE", "YES"}).astype(float)

    f_ids = sorted(df["feeder_id"].unique().tolist())
    f_map = {fid: float(i) for i, fid in enumerate(f_ids)}
    df["feeder_idx"] = df["feeder_id"].map(f_map)
    df = _add_time_feats(df, "timestamp_ist", include_hour=True)

    grp = df.groupby("feeder_id")["load_kva"]
    df["lag_1h_kva"] = grp.shift(1)
    df["lag_24h_kva"] = grp.shift(24)
    df["lag_168h_kva"] = grp.shift(168)
    df["rolling_mean_24h_kva"] = grp.transform(lambda s: s.shift(1).rolling(24).mean())
    df["rolling_mean_168h_kva"] = grp.transform(lambda s: s.shift(1).rolling(168).mean())
    lag_7 = [grp.shift(24 * d) for d in range(1, 8)]
    df["baseline_7d_same_hour_kva"] = pd.concat(lag_7, axis=1).mean(axis=1)

    df = df.dropna(subset=FEEDER_FEATURES + ["load_kva", "baseline_7d_same_hour_kva"]).reset_index(drop=True)
    tr = df[df["split"] == "train"]
    va = df[df["split"] == "val"]
    te = df[df["split"] == "test"]

    X_tr, y_tr = tr[FEEDER_FEATURES].to_numpy(np.float64), tr["load_kva"].to_numpy(np.float64)
    X_va, y_va = va[FEEDER_FEATURES].to_numpy(np.float64), va["load_kva"].to_numpy(np.float64)
    X_te, y_te = te[FEEDER_FEATURES].to_numpy(np.float64), te["load_kva"].to_numpy(np.float64)
    y_te_base = te["baseline_7d_same_hour_kva"].to_numpy(np.float64)

    params = dict(max_iter=260, learning_rate=0.055, max_depth=7, min_samples_leaf=24, l2_regularization=0.1, random_state=seed)
    point = HistGradientBoostingRegressor(loss="squared_error", **params).fit(X_tr, y_tr)
    low = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **params).fit(X_tr, y_tr)
    high = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **params).fit(X_tr, y_tr)

    p_va = np.clip(point.predict(X_va), 0.0, None)
    p_te = np.clip(point.predict(X_te), 0.0, None)
    l_te = np.clip(low.predict(X_te), 0.0, p_te)
    h_te = np.clip(high.predict(X_te), p_te, None)

    val_m = _reg_metrics(y_va, p_va)
    test_m = _reg_metrics(y_te, p_te)
    base_m = _reg_metrics(y_te, y_te_base)
    cov = round(float(np.mean((y_te >= l_te) & (y_te <= h_te)) * 100.0), 2)
    residual_std = float(np.std(y_te - p_te))

    # Persist last 168h tail per feeder inside bundle for instant multi-step inference
    tails = {
        fid: df[df["feeder_id"] == fid].tail(240)[
            ["timestamp_ist", "feeder_id", "load_kva", "load_kw", "temperature_c", "rainfall_mm", "rated_capacity_kva", "utilisation_pct"]
        ].to_dict("records")
        for fid in f_ids
    }

    meta = {
        "model_name": "v6_feeder_demand",
        "algorithm": "HistGradientBoostingRegressor (mean + P10/P90 quantiles)",
        "dataset": "data/kurnool_v6/telemetry.csv (feeder_hourly_reading, 12 feeders, 365 days)",
        "target": "load_kva (apparent power kVA)",
        "split_counts": {"train": int(len(tr)), "val": int(len(va)), "test": int(len(te))},
        "feature_names": FEEDER_FEATURES,
        "val_metrics": val_m,
        "test_metrics": test_m,
        "baseline_7d_same_hour_test_metrics": base_m,
        "p10_p90_coverage_pct": cov,
        "beats_baseline_mae": test_m["mae"] < base_m["mae"],
        "mae_improvement_pct": round(((base_m["mae"] - test_m["mae"]) / max(base_m["mae"], 1e-6)) * 100.0, 2),
    }
    bundle = {
        "point_model": point, "lower_model": low, "upper_model": high,
        "feeder_map": f_map, "cap_map": cap_map, "residual_std_kva": residual_std,
        "recent_tails": tails, "metadata": meta,
    }
    return bundle, meta


def train_v6_transformer_and_anomaly(data_dir: Path, seed: int = 42) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    t = pd.read_csv(data_dir / "telemetry.csv", low_memory=False)
    na = pd.read_csv(data_dir / "network_assets.csv", low_memory=False)
    tx_meta_df = (
        na[na.record_type == "transformer"][["transformer_id", "feeder_id", "rated_capacity_kva", "installation_year"]]
        .drop_duplicates("transformer_id")
        .copy()
    )
    tx_meta_df["rated_capacity_kva"] = pd.to_numeric(tx_meta_df["rated_capacity_kva"], errors="coerce")
    tx_meta_df["installation_year"] = pd.to_numeric(tx_meta_df["installation_year"], errors="coerce").fillna(2016)
    cap_map = dict(zip(tx_meta_df["transformer_id"], tx_meta_df["rated_capacity_kva"]))
    yr_map = dict(zip(tx_meta_df["transformer_id"], tx_meta_df["installation_year"]))
    feeder_of_tx = dict(zip(tx_meta_df["transformer_id"], tx_meta_df["feeder_id"]))

    df = t[t.record_type == "transformer_daily_reading"].copy()
    df = df.sort_values(["transformer_id", "date"]).reset_index(drop=True)
    for col in ("peak_kva", "peak_utilisation_pct", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c", "rainfall_mm"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["rated_capacity_kva"] = df["transformer_id"].map(cap_map).fillna(40.0)
    df["installation_year"] = df["transformer_id"].map(yr_map).fillna(2016.0)
    df["temperature_c"] = df["temperature_c"].fillna(df["temperature_c"].median())
    df["rainfall_mm"] = df["rainfall_mm"].fillna(0.0)
    df["estimated_oil_temperature_c"] = df["estimated_oil_temperature_c"].fillna(df["estimated_oil_temperature_c"].median())
    df["secondary_voltage_v"] = df["secondary_voltage_v"].fillna(415.0)
    df["is_local_event"] = df["local_event_flag"].astype(str).str.upper().isin({"1", "TRUE", "YES"}).astype(float)

    tx_ids = sorted(df["transformer_id"].unique().tolist())
    tx_map = {tid: float(i) for i, tid in enumerate(tx_ids)}
    df["tx_idx"] = df["transformer_id"].map(tx_map)
    df = _add_time_feats(df, "date", include_hour=False)

    grp_p = df.groupby("transformer_id")["peak_kva"]
    grp_u = df.groupby("transformer_id")["peak_utilisation_pct"]
    df["prev_peak_kva"] = grp_p.shift(1)
    df["lag_7d_peak_kva"] = grp_p.shift(7)
    df["rolling_mean_7d_kva"] = grp_p.transform(lambda s: s.shift(1).rolling(7).mean())
    df["rolling_max_7d_util"] = grp_u.transform(lambda s: s.shift(1).rolling(7).max())
    df["prev_oil_temp_c"] = df.groupby("transformer_id")["estimated_oil_temperature_c"].shift(1)
    df["prev_secondary_voltage_v"] = df.groupby("transformer_id")["secondary_voltage_v"].shift(1)
    df["target_residual_kva"] = df["peak_kva"] - df["rolling_mean_7d_kva"]
    df["target_high_risk"] = (df["peak_utilisation_pct"] >= 90.0).astype(np.int32)

    df_clean = df.dropna(subset=TX_FEATURES + ["peak_kva", "target_residual_kva"]).reset_index(drop=True)
    tr, va, te = df_clean[df_clean["split"] == "train"], df_clean[df_clean["split"] == "val"], df_clean[df_clean["split"] == "test"]

    X_tr, X_va, X_te = tr[TX_FEATURES].to_numpy(np.float64), va[TX_FEATURES].to_numpy(np.float64), te[TX_FEATURES].to_numpy(np.float64)
    y_tr_res = tr["target_residual_kva"].to_numpy(np.float64)
    y_tr_cls = tr["target_high_risk"].to_numpy(np.int32)
    y_va_kva = va["peak_kva"].to_numpy(np.float64)
    y_te_kva = te["peak_kva"].to_numpy(np.float64)
    y_te_cls = te["target_high_risk"].to_numpy(np.int32)
    base_va = va["rolling_mean_7d_kva"].to_numpy(np.float64)
    base_te = te["rolling_mean_7d_kva"].to_numpy(np.float64)

    reg_params = dict(max_iter=200, learning_rate=0.05, max_depth=5, random_state=seed)
    res_reg = HistGradientBoostingRegressor(**reg_params).fit(X_tr, y_tr_res)
    res_low = HistGradientBoostingRegressor(loss="quantile", quantile=0.10, **reg_params).fit(X_tr, y_tr_res)
    res_high = HistGradientBoostingRegressor(loss="quantile", quantile=0.90, **reg_params).fit(X_tr, y_tr_res)

    cls_model = GradientBoostingClassifier(n_estimators=180, learning_rate=0.04, max_depth=3, subsample=0.85, random_state=seed)
    cls_model.fit(X_tr, y_tr_cls)

    p_va = np.clip(base_va + res_reg.predict(X_va), 0.0, None)
    p_te = np.clip(base_te + res_reg.predict(X_te), 0.0, None)
    l_te = np.clip(base_te + res_low.predict(X_te), 0.0, p_te)
    h_te = np.clip(base_te + res_high.predict(X_te), p_te, None)

    val_m = _reg_metrics(y_va_kva, p_va)
    test_m = _reg_metrics(y_te_kva, p_te)
    base_m = _reg_metrics(y_te_kva, base_te)
    prob_te = cls_model.predict_proba(X_te)[:, 1]
    has_both = len(np.unique(y_te_cls)) > 1
    cls_metrics = {
        "positive_rate_train_pct": round(float(np.mean(y_tr_cls) * 100.0), 2),
        "positive_rate_test_pct": round(float(np.mean(y_te_cls) * 100.0), 2),
        "roc_auc": round(float(roc_auc_score(y_te_cls, prob_te)), 4) if has_both else None,
        "brier_score": round(float(brier_score_loss(y_te_cls, prob_te)), 4),
        "f1_at_0_35": round(float(f1_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
        "precision_at_0_35": round(float(precision_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
        "recall_at_0_35": round(float(recall_score(y_te_cls, (prob_te >= 0.35).astype(int), zero_division=0)), 4),
    }

    tails = {
        tid: df_clean[df_clean["transformer_id"] == tid].tail(30)[
            ["date", "transformer_id", "peak_kva", "peak_utilisation_pct", "rated_capacity_kva", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c", "rainfall_mm"]
        ].to_dict("records")
        for tid in tx_ids
    }
    tx_meta = {
        "model_name": "v6_transformer_demand",
        "algorithm": "Residual HistGradientBoostingRegressor (mean + P10/P90) + GradientBoostingClassifier (HIGH >=90%)",
        "dataset": "data/kurnool_v6/telemetry.csv (transformer_daily_reading, 16 DTs, 365 days)",
        "target": "peak_kva (rolling_7d + residual) & HIGH risk (>=90% kVA)",
        "split_counts": {"train": int(len(tr)), "val": int(len(va)), "test": int(len(te))},
        "feature_names": TX_FEATURES,
        "val_metrics": val_m,
        "test_metrics": test_m,
        "baseline_7d_test_metrics": base_m,
        "p10_p90_coverage_pct": round(float(np.mean((y_te_kva >= l_te) & (y_te_kva <= h_te)) * 100.0), 2),
        "overload_classifier_test_metrics": cls_metrics,
    }
    tx_bundle = {
        "res_reg": res_reg, "res_low": res_low, "res_high": res_high, "cls_model": cls_model,
        "tx_map": tx_map, "cap_map": cap_map, "yr_map": yr_map, "feeder_of_tx": feeder_of_tx,
        "recent_tails": tails, "metadata": tx_meta,
    }

    # Asset IsolationForest trained on TRAIN split only (no leakage!)
    df_an = df.dropna(subset=["peak_utilisation_pct", "peak_kva", "estimated_oil_temperature_c", "secondary_voltage_v", "temperature_c"]).copy()
    df_an["peak_kva_ratio"] = df_an["peak_kva"] / np.maximum(df_an["rated_capacity_kva"], 1.0)
    an_tr = df_an[df_an["split"] == "train"]
    an_te = df_an[df_an["split"] == "test"]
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
        "model_name": "v6_asset_anomaly",
        "algorithm": "StandardScaler + IsolationForest (fit on train split only)",
        "dataset": "data/kurnool_v6/telemetry.csv (transformer_daily_reading)",
        "split_counts": {"train": int(len(an_tr)), "test": int(len(an_te))},
        "feature_names": ANOM_FEATURES,
        "test_metrics": {
            "flagged_rate_pct": round(float(np.mean(scores_te >= 0.65) * 100.0), 2),
            "mean_score_high_util_days": round(hi_mean, 4),
            "mean_score_normal_days": round(norm_mean, 4),
            "separation_delta": round(hi_mean - norm_mean, 4),
        },
        "note": "Statistical outliers only; NOT proof of equipment failure or theft.",
    }
    an_bundle = {"model": iso, "scaler": scaler, "score_bounds": {"p_low": p_low, "p99": p99}, "metadata": an_meta}
    return tx_bundle, tx_meta, an_bundle, an_meta


def train_v6_consumer_consumption(data_dir: Path, seed: int = 42) -> tuple[dict[str, Any], dict[str, Any]]:
    """Train household consumption regressor & anomaly model on 146k customer_daily_usage rows.

    Strictly excludes `customer_meter_interval_demo` (96 rows) and never touches `expected_fault_label`.
    """
    usecols = [
        "record_type", "service_number", "date", "energy_kwh",
        "consumer_category", "sanctioned_load_kw", "split",
    ]
    df = pd.read_csv(data_dir / "customers.csv", usecols=usecols, low_memory=False)
    df = df[df.record_type == "customer_daily_usage"].copy()
    df["energy_kwh"] = pd.to_numeric(df["energy_kwh"], errors="coerce")
    df["sanctioned_load_kw"] = pd.to_numeric(df["sanctioned_load_kw"], errors="coerce").fillna(2.0)
    df["category_code"] = df["consumer_category"].fillna("Residential").str.lower().map(CATEGORY_MAP).fillna(0.0)
    df = df.sort_values(["service_number", "date"]).reset_index(drop=True)
    df = _add_time_feats(df, "date", include_hour=False)

    grp = df.groupby("service_number")["energy_kwh"]
    df["lag_1d_kwh"] = grp.shift(1)
    df["lag_7d_kwh"] = grp.shift(7)
    df["rolling_mean_7d_kwh"] = grp.transform(lambda s: s.shift(1).rolling(7).mean())
    df = df.dropna(subset=CONSUMER_FEATURES + ["energy_kwh"]).reset_index(drop=True)

    tr, va, te = df[df["split"] == "train"], df[df["split"] == "val"], df[df["split"] == "test"]
    X_tr, y_tr = tr[CONSUMER_FEATURES].to_numpy(np.float64), tr["energy_kwh"].to_numpy(np.float64)
    X_va, y_va = va[CONSUMER_FEATURES].to_numpy(np.float64), va["energy_kwh"].to_numpy(np.float64)
    X_te, y_te = te[CONSUMER_FEATURES].to_numpy(np.float64), te["energy_kwh"].to_numpy(np.float64)
    base_te = te["rolling_mean_7d_kwh"].to_numpy(np.float64)

    reg = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.055, max_depth=6, random_state=seed).fit(X_tr, y_tr)
    p_va = np.clip(reg.predict(X_va), 0.0, None)
    p_te = np.clip(reg.predict(X_te), 0.0, None)

    # Fit IsolationForest on train residuals + consumption + category
    res_tr = y_tr - np.clip(reg.predict(X_tr), 0.0, None)
    res_te = y_te - p_te
    iso_tr = np.column_stack([y_tr, res_tr, np.abs(res_tr), tr["sanctioned_load_kw"].to_numpy(np.float64)])
    iso_te = np.column_stack([y_te, res_te, np.abs(res_te), te["sanctioned_load_kw"].to_numpy(np.float64)])
    scaler = StandardScaler()
    iso_tr_s = scaler.fit_transform(iso_tr)
    iso = IsolationForest(n_estimators=150, contamination=0.03, random_state=seed).fit(iso_tr_s)
    anom_flags = (iso.predict(scaler.transform(iso_te)) == -1).mean() * 100.0

    val_m = _reg_metrics(y_va, p_va)
    test_m = _reg_metrics(y_te, p_te)
    base_m = _reg_metrics(y_te, base_te)

    meta = {
        "model_name": "v6_consumer_consumption",
        "algorithm": "HistGradientBoostingRegressor + IsolationForest (400 consumers x 365 days)",
        "dataset": "data/kurnool_v6/customers.csv (customer_daily_usage; meter_30min_demo held out)",
        "target": "energy_kwh (daily household/commercial consumption)",
        "split_counts": {"train": int(len(tr)), "val": int(len(va)), "test": int(len(te))},
        "feature_names": CONSUMER_FEATURES,
        "val_metrics": val_m,
        "test_metrics": test_m,
        "baseline_7d_test_metrics": base_m,
        "test_anomaly_rate_pct": round(float(anom_flags), 2),
        "theft_allegation_blocked": True,
    }
    bundle = {"reg_model": reg, "iso_model": iso, "iso_scaler": scaler, "metadata": meta}
    return bundle, meta


def train_all_v6(data_dir: Path | None = None, models_dir: Path | None = None, seed: int = 42) -> dict[str, Any]:
    d_dir = data_dir or V6_DATA_DIR
    m_dir = models_dir or V6_MODELS_DIR
    m_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    f_bundle, f_meta = train_v6_feeder_demand(d_dir, seed=seed)
    joblib.dump(f_bundle, m_dir / "v6_feeder_demand.joblib", compress=3)
    logger.info("Saved v6_feeder_demand.joblib (test MAE=%.4f kVA, R2=%.4f)", f_meta["test_metrics"]["mae"], f_meta["test_metrics"]["r2"])

    tx_bundle, tx_meta, an_bundle, an_meta = train_v6_transformer_and_anomaly(d_dir, seed=seed)
    joblib.dump(tx_bundle, m_dir / "v6_transformer_demand.joblib", compress=3)
    joblib.dump(an_bundle, m_dir / "v6_asset_anomaly.joblib", compress=3)
    logger.info("Saved v6_transformer_demand.joblib & v6_asset_anomaly.joblib")

    c_bundle, c_meta = train_v6_consumer_consumption(d_dir, seed=seed)
    joblib.dump(c_bundle, m_dir / "v6_consumer_consumption.joblib", compress=3)
    logger.info("Saved v6_consumer_consumption.joblib")

    summary = {
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "dataset_dir": str(d_dir),
        "excluded_from_training": [
            "PS-F12 held-out scenario fixtures",
            "customer_meter_interval_demo (96 rows; expected_fault_label never used as feature)",
            "synthetic outage_fault_event labels (no supervised outage classifier trained)",
        ],
        "disclaimer": (
            "SYNTHETIC DEMONSTRATION: Trained on Kurnool V6 synthetic 365-day dataset. "
            "Risk bands (LOW <70%, MEDIUM 70-<90%, HIGH >=90%) are mock thresholds."
        ),
        "models": {
            "v6_feeder_demand": f_meta,
            "v6_transformer_demand": tx_meta,
            "v6_asset_anomaly": an_meta,
            "v6_consumer_consumption": c_meta,
        },
    }
    (m_dir / "metadata.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(train_all_v6(), indent=2))
