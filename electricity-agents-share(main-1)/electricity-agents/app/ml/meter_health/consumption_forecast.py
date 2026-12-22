"""Gradient Boosting Regressor predicting expected household interval consumption (kWh).

Uses a strict chronological train/test split per dataset (NO future leakage).
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

CATEGORY_MAP = {"residential": 0.0, "commercial": 1.0, "agricultural": 2.0, "industrial": 3.0}

FEATURE_COLS = [
    "hour_sin",
    "hour_cos",
    "dow",
    "is_weekend",
    "temperature_c",
    "category_code",
    "lag_1",
    "lag_4",
    "rolling_mean_8",
]


def _derive_interval_consumption(df: pd.DataFrame) -> pd.DataFrame:
    """Derive 15-min interval kWh from cumulative register delta (or power * dt if missing)."""
    df = df.sort_values(["meter_id", "timestamp"]).reset_index(drop=True)
    dt = pd.to_datetime(df["timestamp"])
    df["dt"] = dt
    df["dt_hours"] = df.groupby("meter_id")["dt"].diff().dt.total_seconds().div(3600.0).fillna(0.25)
    df["dt_hours"] = df["dt_hours"].clip(lower=0.05, upper=6.0)

    cum_diff = df.groupby("meter_id")["cumulative_energy_kwh"].diff()
    # Handle register resets cleanly by falling back to historical or active_power * dt
    power_est = df["active_power_kw"].fillna(0.0) * df["dt_hours"]
    interval_kwh = cum_diff.where((cum_diff >= 0) & cum_diff.notna(), power_est)
    df["observed_interval_kwh"] = interval_kwh.fillna(df["historical_consumption_kwh"].fillna(0.0)).clip(lower=0.0)

    # Feature engineering strictly from PAST observations (shift >= 1)
    hr = dt.dt.hour.astype(float) + dt.dt.minute.astype(float) / 60.0
    df["hour_sin"] = np.sin(2.0 * np.pi * hr / 24.0)
    df["hour_cos"] = np.cos(2.0 * np.pi * hr / 24.0)
    df["dow"] = dt.dt.day_of_week.astype(float)
    df["is_weekend"] = (df["dow"] >= 5).astype(float)
    df["temperature_c"] = df["temperature_c"].fillna(29.0).astype(float)
    df["category_code"] = (
        df["consumer_category"].fillna("Residential").str.lower().map(CATEGORY_MAP).fillna(0.0)
    )

    grp = df.groupby("meter_id")["observed_interval_kwh"]
    df["lag_1"] = grp.shift(1)
    df["lag_4"] = grp.shift(4)
    df["rolling_mean_8"] = grp.transform(lambda s: s.shift(1).rolling(8, min_periods=1).mean())
    return df


def fit_and_predict_consumption(readings: list[dict[str, Any]], seed: int = 42) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fit GradientBoostingRegressor chronologically and attach expected_kwh + residuals."""
    df = pd.DataFrame(readings)
    if df.empty:
        return df, {"status": "no_data", "training_samples": 0}

    df = _derive_interval_consumption(df)
    usable = df.dropna(subset=FEATURE_COLS + ["observed_interval_kwh"]).copy()
    # Train only on OK-communication non-outage baseline rows when available
    clean_mask = (
        (usable["communication_status"].fillna("OK").str.upper() == "OK")
        & (~usable["outage_event"].fillna(False).astype(bool))
        & (usable["diagnostic_error_code"].fillna("NONE").str.upper() == "NONE")
    )
    train_pool = usable[clean_mask] if clean_mask.sum() >= 30 else usable

    # Strict chronological 80/20 split by timestamp
    timestamps = sorted(train_pool["dt"].unique().tolist())
    if len(timestamps) < 10:
        # Too few points for ML — fall back cleanly to rolling_mean_8 baseline
        df["expected_interval_kwh"] = df["rolling_mean_8"].fillna(df["observed_interval_kwh"])
        df["prediction_residual_kwh"] = df["observed_interval_kwh"] - df["expected_interval_kwh"]
        return df, {"status": "baseline_only_few_timestamps", "training_samples": len(train_pool)}

    split_ts = timestamps[int(len(timestamps) * 0.80)]
    train_df = train_pool[train_pool["dt"] < split_ts]
    test_df = train_pool[train_pool["dt"] >= split_ts]

    X_train = train_df[FEATURE_COLS].to_numpy(dtype=np.float64)
    y_train = train_df["observed_interval_kwh"].to_numpy(dtype=np.float64)

    model = GradientBoostingRegressor(
        n_estimators=120, learning_rate=0.06, max_depth=3, random_state=seed
    )
    model.fit(X_train, y_train)

    metrics: dict[str, Any] = {
        "model": "GradientBoostingRegressor",
        "split_method": "chronological_80_20",
        "training_samples": int(len(train_df)),
        "test_samples": int(len(test_df)),
    }
    if len(test_df) >= 5:
        X_test = test_df[FEATURE_COLS].to_numpy(dtype=np.float64)
        y_test = test_df["observed_interval_kwh"].to_numpy(dtype=np.float64)
        y_pred = np.clip(model.predict(X_test), 0.0, None)
        base_pred = test_df["rolling_mean_8"].to_numpy(dtype=np.float64)
        metrics.update({
            "mae_kwh": round(float(mean_absolute_error(y_test, y_pred)), 4),
            "baseline_mae_kwh": round(float(mean_absolute_error(y_test, base_pred)), 4),
            "rmse_kwh": round(float(np.sqrt(mean_squared_error(y_test, y_pred))), 4),
            "r2": round(float(r2_score(y_test, y_pred)), 4),
        })

    # Predict expected consumption across all usable rows
    df["expected_interval_kwh"] = df["rolling_mean_8"].fillna(df["observed_interval_kwh"])
    valid_idx = df[FEATURE_COLS].dropna().index
    if len(valid_idx) > 0:
        preds = np.clip(model.predict(df.loc[valid_idx, FEATURE_COLS].to_numpy(dtype=np.float64)), 0.0, None)
        df.loc[valid_idx, "expected_interval_kwh"] = preds
    df["prediction_residual_kwh"] = df["observed_interval_kwh"] - df["expected_interval_kwh"]
    return df, metrics
