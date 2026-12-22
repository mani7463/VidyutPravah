"""Model 1: Feeder Demand Forecasting (Next-Hour Load in kVA).

Purpose:
    Forecasts next-hour feeder apparent-power load (kVA) for all 8 Kurnool
    feeders using a Random Forest Regressor trained strictly on historical
    observations with chronological train/test splitting.

Input dataset:
    Feeder_Load_Hourly.csv (35,136 hourly rows = 8 feeders x 183 days x 24 hrs)

Leakage controls:
    - All lags (1h, 24h, 168h) and rolling statistics (6h, 24h) are computed
      per feeder using strictly past observations (shifted by >= 1 hour).
    - Exogenous weather inputs (temperature_c, rainfall_mm) use t-1h values so
      forecasting hour t never reads actual weather measured at hour t.
    - Final 28 days are held out chronologically as the untouched test set.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from . import PROTOTYPE_DISCLAIMER
from .data_preprocessing import (
    RANDOM_SEED,
    chronological_split_by_days,
    classify_utilisation_risk,
    compute_utilisation_pct,
    get_project_paths,
    load_feeder_hourly,
    to_json_safe,
)
from .evaluation import (
    compare_with_baseline,
    compute_regression_metrics,
    plot_actual_vs_predicted,
    plot_feature_importance,
)

logger = logging.getLogger(__name__)

MODEL_NAME = "FeederDemandRandomForest"
MODEL_VERSION = "1.0.0"

NUMERIC_FEATURES = [
    "hour",
    "day_of_week",
    "month",
    "is_weekend",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_holiday_or_festival",
    "lag_1h",
    "lag_24h",
    "lag_168h",
    "rolling_mean_6h",
    "rolling_mean_24h",
    "rolling_std_24h",
    "rolling_max_24h",
    "temperature_c_lag1h",
    "rainfall_mm_lag1h",
]
CATEGORICAL_FEATURES = ["feeder_id"]
ALL_FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
TARGET_COL = "load_kva"


def engineer_feeder_features(df: pd.DataFrame) -> pd.DataFrame:
    """Create time-based, lag, and strictly past-only rolling features per feeder."""
    out = df.sort_values(["feeder_id", "timestamp_ist"]).copy()

    # Calendar / time-based features known in advance for target hour t
    out["hour"] = out["timestamp_ist"].dt.hour.astype(int)
    dow_attr = out["timestamp_ist"].dt.day_of_week if hasattr(out["timestamp_ist"].dt, "day_of_week") else out["timestamp_ist"].dt.dayofweek
    out["day_of_week"] = dow_attr.astype(int)
    out["month"] = out["timestamp_ist"].dt.month.astype(int)
    out["is_weekend"] = (out["day_of_week"] >= 5).astype(int)
    out["hour_sin"] = np.sin(2.0 * np.pi * out["hour"] / 24.0)
    out["hour_cos"] = np.cos(2.0 * np.pi * out["hour"] / 24.0)
    out["dow_sin"] = np.sin(2.0 * np.pi * out["day_of_week"] / 7.0)
    out["dow_cos"] = np.cos(2.0 * np.pi * out["day_of_week"] / 7.0)
    if "is_holiday_or_festival" not in out.columns:
        out["is_holiday_or_festival"] = (
            out.get("holiday_event", pd.Series("None", index=out.index))
            .fillna("None")
            .astype(str)
            .ne("None")
            .astype(int)
        )

    grp = out.groupby("feeder_id", sort=False)

    # Historical lag features (strictly past)
    out["lag_1h"] = grp[TARGET_COL].shift(1)
    out["lag_24h"] = grp[TARGET_COL].shift(24)
    out["lag_168h"] = grp[TARGET_COL].shift(168)

    # Past-only rolling statistics (shift(1) before rolling eliminates leakage)
    shifted_load = grp[TARGET_COL].shift(1)
    out["rolling_mean_6h"] = (
        shifted_load.groupby(out["feeder_id"]).rolling(window=6, min_periods=6).mean().reset_index(level=0, drop=True)
    )
    out["rolling_mean_24h"] = (
        shifted_load.groupby(out["feeder_id"]).rolling(window=24, min_periods=24).mean().reset_index(level=0, drop=True)
    )
    out["rolling_std_24h"] = (
        shifted_load.groupby(out["feeder_id"]).rolling(window=24, min_periods=24).std().reset_index(level=0, drop=True)
    )
    out["rolling_max_24h"] = (
        shifted_load.groupby(out["feeder_id"]).rolling(window=24, min_periods=24).max().reset_index(level=0, drop=True)
    )

    # Past-only exogenous weather inputs
    out["temperature_c_lag1h"] = grp["temperature_c"].shift(1)
    out["rainfall_mm_lag1h"] = grp["rainfall_mm"].shift(1)

    return out


def build_feeder_pipeline(n_estimators: int = 200, random_state: int = RANDOM_SEED) -> Pipeline:
    """Construct scikit-learn preprocessing + Random Forest Regressor pipeline."""
    preprocessor = ColumnTransformer(
        transformers=[
            ("num", "passthrough", NUMERIC_FEATURES),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL_FEATURES),
        ]
    )
    model = RandomForestRegressor(
        n_estimators=n_estimators,
        max_depth=20,
        min_samples_leaf=2,
        n_jobs=-1,
        random_state=random_state,
    )
    return Pipeline(steps=[("preprocessor", preprocessor), ("model", model)])


def generate_next_hour_forecasts(
    raw_df: pd.DataFrame,
    pipeline: Pipeline,
) -> pd.DataFrame:
    """Generate next-hour (max_timestamp + 1h) load_kva forecasts for all feeders."""
    rows: list[dict[str, Any]] = []
    for feeder_id, grp in raw_df.sort_values("timestamp_ist").groupby("feeder_id"):
        grp = grp.reset_index(drop=True)
        if len(grp) < 168:
            logger.warning("Feeder %s has fewer than 168 hours (%d); skipping.", feeder_id, len(grp))
            continue

        last_ts = grp["timestamp_ist"].iloc[-1]
        next_ts = last_ts + pd.Timedelta(hours=1)
        loads = grp[TARGET_COL].to_numpy(dtype=float)

        lag_1h = float(loads[-1])
        lag_24h = float(loads[-24])
        lag_168h = float(loads[-168])
        rolling_mean_6h = float(np.mean(loads[-6:]))
        rolling_mean_24h = float(np.mean(loads[-24:]))
        rolling_std_24h = float(np.std(loads[-24:], ddof=1))
        rolling_max_24h = float(np.max(loads[-24:]))
        temp_lag1h = float(grp["temperature_c"].iloc[-1])
        rain_lag1h = float(grp["rainfall_mm"].iloc[-1])
        rated_cap = float(grp["rated_capacity_kva"].iloc[-1])
        substation_id = str(grp["substation_id"].iloc[-1])

        hour = int(next_ts.hour)
        dow = int(next_ts.day_of_week if hasattr(next_ts, "day_of_week") else next_ts.dayofweek)
        feat_row = {
            "feeder_id": str(feeder_id),
            "hour": hour,
            "day_of_week": dow,
            "month": int(next_ts.month),
            "is_weekend": int(dow >= 5),
            "hour_sin": np.sin(2.0 * np.pi * hour / 24.0),
            "hour_cos": np.cos(2.0 * np.pi * hour / 24.0),
            "dow_sin": np.sin(2.0 * np.pi * dow / 7.0),
            "dow_cos": np.cos(2.0 * np.pi * dow / 7.0),
            "is_holiday_or_festival": 0,
            "lag_1h": lag_1h,
            "lag_24h": lag_24h,
            "lag_168h": lag_168h,
            "rolling_mean_6h": rolling_mean_6h,
            "rolling_mean_24h": rolling_mean_24h,
            "rolling_std_24h": rolling_std_24h,
            "rolling_max_24h": rolling_max_24h,
            "temperature_c_lag1h": temp_lag1h,
            "rainfall_mm_lag1h": rain_lag1h,
        }
        X_next = pd.DataFrame([feat_row])[ALL_FEATURES]
        pred_kva = float(pipeline.predict(X_next)[0])
        # Compute tree-spread uncertainty (std across ensemble trees)
        X_trans = pipeline.named_steps["preprocessor"].transform(X_next)
        tree_preds = np.array([t.predict(X_trans)[0] for t in pipeline.named_steps["model"].estimators_])
        pred_std = float(np.std(tree_preds))
        pred_util = float(compute_utilisation_pct(pred_kva, rated_cap))
        src_ts_tag = last_ts.strftime("%Y%m%dT%H%M")

        rows.append(
            {
                "feeder_id": str(feeder_id),
                "substation_id": substation_id,
                "last_observed_timestamp_ist": last_ts.isoformat(),
                "forecast_timestamp_ist": next_ts.isoformat(),
                "last_observed_load_kva": round(lag_1h, 2),
                "same_hour_previous_day_kva": round(lag_24h, 2),
                "predicted_load_kva": round(pred_kva, 2),
                "ensemble_std_kva": round(pred_std, 2),
                "approx_interval_low_kva": round(max(0.0, pred_kva - 1.96 * pred_std), 2),
                "approx_interval_high_kva": round(pred_kva + 1.96 * pred_std, 2),
                "rated_capacity_kva": round(rated_cap, 2),
                "predicted_utilisation_pct": round(pred_util, 2),
                "risk_level": classify_utilisation_risk(pred_util),
                "supporting_evidence_ids": [f"EV-FL-{feeder_id}-{src_ts_tag}"],
                "verification_status": "MODEL INFERENCE",
                "model_name": MODEL_NAME,
                "model_version": MODEL_VERSION,
            }
        )

    return pd.DataFrame(rows).sort_values("feeder_id").reset_index(drop=True)


def run_feeder_forecasting(
    *,
    data_dir: Optional[Path | str] = None,
    base_dir: Optional[Path | str] = None,
    test_days: int = 28,
    n_estimators: int = 200,
) -> dict[str, Any]:
    """Train, evaluate, plot, forecast, and persist Model 1 artifacts."""
    paths = get_project_paths(base_dir)
    raw_df = load_feeder_hourly(data_dir)
    feat_df = engineer_feeder_features(raw_df)

    # Drop initial warmup rows lacking 168h lag
    model_df = feat_df.dropna(subset=ALL_FEATURES + [TARGET_COL]).reset_index(drop=True)
    train_df, test_df, split_cutoff = chronological_split_by_days(
        model_df, date_col="timestamp_ist", test_days=test_days
    )

    X_train, y_train = train_df[ALL_FEATURES], train_df[TARGET_COL]
    X_test, y_test = test_df[ALL_FEATURES], test_df[TARGET_COL]

    pipeline = build_feeder_pipeline(n_estimators=n_estimators, random_state=RANDOM_SEED)
    pipeline.fit(X_train, y_train)

    y_pred = pipeline.predict(X_test)
    # Required baseline: previous-day same-hour load (lag_24h)
    y_baseline = test_df["lag_24h"].to_numpy(dtype=float)

    rf_metrics = compute_regression_metrics(y_test, y_pred)
    base_metrics = compute_regression_metrics(y_test, y_baseline)
    comparison = compare_with_baseline(rf_metrics, base_metrics)

    # Per-feeder breakdown
    test_results = test_df[
        ["timestamp_ist", "feeder_id", "substation_id", "rated_capacity_kva", TARGET_COL, "lag_24h"]
    ].copy()
    test_results["predicted_load_kva"] = y_pred
    test_results["residual_kva"] = test_results[TARGET_COL] - test_results["predicted_load_kva"]

    per_feeder_metrics: dict[str, Any] = {}
    for fid, grp in test_results.groupby("feeder_id"):
        per_feeder_metrics[str(fid)] = {
            "random_forest": compute_regression_metrics(grp[TARGET_COL], grp["predicted_load_kva"]),
            "baseline_lag_24h": compute_regression_metrics(grp[TARGET_COL], grp["lag_24h"]),
        }

    # Save predictions
    test_pred_path = paths["predictions"] / "feeder_test_predictions.csv"
    test_results.to_csv(test_pred_path, index=False)

    # Generate next-hour forecasts for all feeders
    forecast_df = generate_next_hour_forecasts(raw_df, pipeline)
    forecast_csv_path = paths["predictions"] / "feeder_next_hour_forecast.csv"
    forecast_json_path = paths["predictions"] / "feeder_next_hour_forecast.json"
    forecast_df.to_csv(forecast_csv_path, index=False)
    with forecast_json_path.open("w", encoding="utf-8") as fh:
        json.dump(
            to_json_safe(
                {
                    "disclaimer": PROTOTYPE_DISCLAIMER,
                    "model_name": MODEL_NAME,
                    "model_version": MODEL_VERSION,
                    "measurement_unit": "kVA (apparent power)",
                    "forecast_count": len(forecast_df),
                    "forecasts": forecast_df.to_dict(orient="records"),
                }
            ),
            fh,
            indent=2,
        )

    # Plots: representative feeder time series + global parity
    rep_feeder = "KUR-F01"
    rep_df = test_results[test_results["feeder_id"] == rep_feeder].sort_values("timestamp_ist")
    plot_path = paths["graphs"] / "feeder_actual_vs_predicted.png"
    plot_actual_vs_predicted(
        rep_df["timestamp_ist"],
        rep_df[TARGET_COL],
        rep_df["predicted_load_kva"],
        y_baseline=rep_df["lag_24h"],
        title=f"Model 1 — Feeder Hourly Demand Forecasting ({rep_feeder}, Next-Hour kVA)",
        ylabel="Feeder Load (kVA)",
        output_path=plot_path,
        max_points=336,  # last 14 days for crisp visual readability
    )

    encoded_names = list(
        pipeline.named_steps["preprocessor"].get_feature_names_out()
    )
    fi_path = paths["graphs"] / "feeder_feature_importance.png"
    plot_feature_importance(
        [n.replace("num__", "").replace("cat__", "") for n in encoded_names],
        pipeline.named_steps["model"].feature_importances_,
        title="Model 1 — Feeder Demand Random Forest Feature Importance",
        output_path=fi_path,
    )

    # Save trained model bundle + preprocessing configuration
    model_artifact = {
        "pipeline": pipeline,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "target_col": TARGET_COL,
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "all_features": ALL_FEATURES,
        "random_seed": RANDOM_SEED,
        "split_cutoff": split_cutoff.isoformat(),
        "test_days": test_days,
        "disclaimer": PROTOTYPE_DISCLAIMER,
    }
    model_path = paths["models"] / "feeder_demand_model.joblib"
    joblib.dump(model_artifact, model_path)

    summary = to_json_safe(
        {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "dataset": "Feeder_Load_Hourly.csv",
            "target": "load_kva (next-hour apparent power in kVA)",
            "split": {
                "method": "chronological",
                "train_rows": len(train_df),
                "test_rows": len(test_df),
                "test_days": test_days,
                "train_end_exclusive": split_cutoff.isoformat(),
                "test_start": test_df["timestamp_ist"].min().isoformat(),
                "test_end": test_df["timestamp_ist"].max().isoformat(),
            },
            "metrics": {
                "random_forest": rf_metrics,
                "baseline_previous_day_same_hour": base_metrics,
                "comparison_vs_baseline": comparison,
            },
            "per_feeder_metrics": per_feeder_metrics,
            "artifacts": {
                "model_file": str(model_path),
                "test_predictions_csv": str(test_pred_path),
                "next_hour_forecast_csv": str(forecast_csv_path),
                "next_hour_forecast_json": str(forecast_json_path),
                "actual_vs_predicted_plot": str(plot_path),
                "feature_importance_plot": str(fi_path),
            },
        }
    )
    logger.info(
        "Model 1 complete — RF RMSE=%.3f kVA vs Baseline RMSE=%.3f kVA (R2=%.4f)",
        rf_metrics["rmse"],
        base_metrics["rmse"],
        rf_metrics["r2"],
    )
    return summary
