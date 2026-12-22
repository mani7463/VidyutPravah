"""Unit tests for data preprocessing, validation, units, and chronological splitting."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data_preprocessing import (
    chronological_split_by_days,
    classify_utilisation_risk,
    compute_utilisation_pct,
    load_csv,
    load_dt_telemetry_daily,
    load_feeder_hourly,
    validate_columns,
)


def test_classify_utilisation_risk_thresholds():
    assert classify_utilisation_risk(0.0) == "LOW"
    assert classify_utilisation_risk(69.99) == "LOW"
    assert classify_utilisation_risk(70.0) == "MEDIUM"
    assert classify_utilisation_risk(89.99) == "MEDIUM"
    assert classify_utilisation_risk(90.0) == "HIGH"
    assert classify_utilisation_risk(112.5) == "HIGH"
    assert classify_utilisation_risk(float("nan")) == "UNKNOWN"


def test_compute_utilisation_pct_valid_and_invalid():
    assert compute_utilisation_pct(230.0, 250.0) == pytest.approx(92.0)
    with pytest.raises(ValueError):
        compute_utilisation_pct(100.0, 0.0)
    with pytest.raises(ValueError):
        compute_utilisation_pct(100.0, -50.0)


def test_missing_file_raises_clear_error():
    with pytest.raises(FileNotFoundError):
        load_csv("DOES_NOT_EXIST.csv")


def test_validate_columns_raises_on_missing():
    df = pd.DataFrame({"a": [1], "b": [2]})
    with pytest.raises(ValueError, match="missing required column"):
        validate_columns(df, ["a", "c"], "dummy_table")


def test_feeder_and_dt_loading_no_duplicates_and_sorted():
    fl = load_feeder_hourly()
    assert len(fl) == 35136
    assert fl["feeder_id"].nunique() == 8
    assert fl.duplicated(subset=["feeder_id", "timestamp_ist"]).sum() == 0
    for _, grp in fl.groupby("feeder_id"):
        assert grp["timestamp_ist"].is_monotonic_increasing

    dt = load_dt_telemetry_daily()
    assert len(dt) == 4392
    assert dt["transformer_id"].nunique() == 24
    assert dt.duplicated(subset=["transformer_id", "date"]).sum() == 0
    for _, grp in dt.groupby("transformer_id"):
        assert grp["date"].is_monotonic_increasing


def test_chronological_split_strict_ordering():
    df = pd.DataFrame({"date": pd.date_range("2026-01-01", periods=100, freq="D"), "val": range(100)})
    train, test, cutoff = chronological_split_by_days(df, "date", test_days=28)
    assert len(test) == 28
    assert len(train) == 72
    assert train["date"].max() < cutoff
    assert test["date"].min() >= cutoff
