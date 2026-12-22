"""Unit tests for leakage prevention and model outputs across Models 1–5."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data_preprocessing import (
    get_project_paths,
    load_dt_telemetry_daily,
    load_feeder_hourly,
)
from src.feeder_forecasting import engineer_feeder_features
from src.transformer_forecasting import engineer_transformer_features


def test_feeder_feature_engineering_no_future_leakage():
    df = load_feeder_hourly()
    sub = df[df["feeder_id"] == "KUR-F01"].head(300).copy()
    feat_orig = engineer_feeder_features(sub)

    # Perturb the final observation sharply; features for ALL earlier rows must be unchanged
    sub_mod = sub.copy()
    sub_mod.loc[sub_mod.index[-1], "load_kva"] = 99999.0
    sub_mod.loc[sub_mod.index[-1], "temperature_c"] = 99.0
    feat_mod = engineer_feeder_features(sub_mod)

    check_cols = [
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
    pd.testing.assert_frame_equal(
        feat_orig.iloc[:-1][check_cols].reset_index(drop=True),
        feat_mod.iloc[:-1][check_cols].reset_index(drop=True),
    )


def test_transformer_feature_engineering_no_future_leakage():
    df = load_dt_telemetry_daily()
    sub = df[df["transformer_id"] == "KUR-F01-T01"].copy()
    feat_orig = engineer_transformer_features(sub)

    sub_mod = sub.copy()
    sub_mod.loc[sub_mod.index[-1], "peak_kva"] = 99999.0
    sub_mod.loc[sub_mod.index[-1], "temperature_c"] = 99.0
    feat_mod = engineer_transformer_features(sub_mod)

    check_cols = [
        "lag_1d_kva",
        "lag_7d_kva",
        "lag_14d_kva",
        "rolling_mean_7d_kva",
        "rolling_mean_14d_kva",
        "temperature_c_lag1d",
        "temp_rolling_mean_7d",
    ]
    pd.testing.assert_frame_equal(
        feat_orig.iloc[:-1][check_cols].reset_index(drop=True),
        feat_mod.iloc[:-1][check_cols].reset_index(drop=True),
    )


def test_saved_models_and_forecasts_exist_if_pipeline_run():
    paths = get_project_paths(ROOT)
    meta_path = paths["models"] / "model_metadata.json"
    assert meta_path.exists(), "Run `python run_all.py` before running integration tests."
    with meta_path.open("r", encoding="utf-8") as fh:
        meta = json.load(fh)

    assert (paths["models"] / "feeder_demand_model.joblib").exists()
    assert (paths["models"] / "transformer_demand_model.joblib").exists()
    assert (paths["models"] / "feeder_anomaly_model.joblib").exists()
    assert (paths["models"] / "transformer_anomaly_model.joblib").exists()

    m1_rf = meta["models"]["model_1_feeder_demand_forecasting"]["metrics"]["random_forest"]
    m2_rf = meta["models"]["model_2_transformer_demand_forecasting"]["metrics"]["random_forest"]
    assert m1_rf["n_samples"] > 0
    assert m2_rf["n_samples"] > 0

    # Ensure Model 5 did NOT claim calibrated probabilities
    assert meta["models"]["model_5_outage_risk_intelligence"]["calibrated_probability_modelling_justified"] is False
