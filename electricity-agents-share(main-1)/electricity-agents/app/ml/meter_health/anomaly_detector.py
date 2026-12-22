"""Isolation Forest anomaly detection over household usage, rolling stats, and residuals."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

ANOMALY_FEATURES = [
    "observed_interval_kwh",
    "rolling_mean_8",
    "rolling_std_8",
    "prediction_residual_kwh",
    "abs_residual_kwh",
    "voltage_v",
    "current_a",
    "power_factor",
]


def score_meter_anomalies(df: pd.DataFrame, seed: int = 42) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute normalized IsolationForest anomaly scores in [0, 1] per reading."""
    if df.empty:
        return df, {"model": "IsolationForest", "rows_scored": 0}

    work = df.copy()
    work["rolling_std_8"] = (
        work.groupby("meter_id")["observed_interval_kwh"]
        .transform(lambda s: s.shift(1).rolling(8, min_periods=2).std())
        .fillna(0.05)
    )
    work["abs_residual_kwh"] = work["prediction_residual_kwh"].abs().fillna(0.0)

    # Fill missing telemetry safely for scoring only (missingness is flagged separately by consistency_checker)
    X_df = work[ANOMALY_FEATURES].copy()
    medians = X_df.median(numeric_only=True).fillna(0.0)
    X_df = X_df.fillna(medians)
    X = X_df.to_numpy(dtype=np.float64)

    # Fit on healthy non-outage, OK-comm baseline slice to avoid poisoning the model
    healthy_mask = (
        (work["communication_status"].fillna("OK").str.upper() == "OK")
        & (~work["outage_event"].fillna(False).astype(bool))
        & (work["diagnostic_error_code"].fillna("NONE").str.upper() == "NONE")
    ).to_numpy()
    fit_X = X[healthy_mask] if healthy_mask.sum() >= 25 else X

    scaler = StandardScaler()
    fit_scaled = scaler.fit_transform(fit_X)
    all_scaled = scaler.transform(X)

    iso = IsolationForest(n_estimators=150, contamination=0.04, random_state=seed)
    iso.fit(fit_scaled)

    fit_raw = iso.decision_function(fit_scaled)
    p99 = float(np.percentile(fit_raw, 99))
    p_low = float(np.percentile(fit_raw, 1) - 0.08)
    raw_all = iso.decision_function(all_scaled)
    norm_scores = np.clip((p99 - raw_all) / max(p99 - p_low, 1e-6), 0.0, 1.0)

    work["ml_anomaly_score"] = np.round(norm_scores, 4)
    metrics = {
        "model": "IsolationForest",
        "fit_samples": int(len(fit_X)),
        "rows_scored": int(len(work)),
        "high_anomaly_rate_pct": round(float(np.mean(norm_scores >= 0.65) * 100.0), 2),
    }
    return work, metrics
