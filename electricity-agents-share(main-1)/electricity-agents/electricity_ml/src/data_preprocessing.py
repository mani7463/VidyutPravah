"""Data loading, validation, and leakage-free preprocessing utilities.

Purpose:
    Centralizes path resolution, CSV loading with missing-file handling,
    required-column validation, timestamp parsing, deduplication, missing-value
    imputation, and chronological feature engineering helpers for all 5 ML modules.

Important domain safeguards (matching dataset README.txt & Mock_RAG_Rules.csv):
    - Feeder_Load_Hourly.csv and DT_Telemetry_Daily.csv are kept strictly separate.
    - Transformer_Load_Daily.csv (legacy consumer-sample aggregation) is NOT
      conflated with DT_Telemetry_Daily.csv (simulated full-asset telemetry).
    - Scenario_F12_* fixture tables are excluded from baseline model training.
    - Apparent power (kVA) is always compared to rated capacity (kVA); kW and kVA
      are never mixed.
"""

from __future__ import annotations

import logging
import zipfile
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# Prototype utilisation thresholds documented in Mock_RAG_Rules.csv (POL01)
RISK_THRESHOLD_MEDIUM = 70.0
RISK_THRESHOLD_HIGH = 90.0

RANDOM_SEED = 42


def get_project_paths(base_dir: Optional[Path | str] = None) -> dict[str, Path]:
    """Resolve all project directories consistently for local VS Code and Google Colab."""
    if base_dir is None:
        root = Path(__file__).resolve().parent.parent
    else:
        root = Path(base_dir).resolve()

    paths = {
        "root": root,
        "datasets": root / "datasets" / "original_csv_files",
        "models": root / "models",
        "outputs": root / "outputs",
        "predictions": root / "outputs" / "predictions",
        "alerts": root / "outputs" / "alerts",
        "evidence_reports": root / "outputs" / "evidence_reports",
        "graphs": root / "outputs" / "graphs",
        "notebooks": root / "notebooks",
    }
    for key in ("models", "predictions", "alerts", "evidence_reports", "graphs"):
        paths[key].mkdir(parents=True, exist_ok=True)
    return paths


def ensure_dataset_extracted(
    zip_path: Path | str,
    target_dir: Optional[Path | str] = None,
) -> Path:
    """Extract the Kurnool ZIP archive if CSV files are not yet present."""
    paths = get_project_paths()
    dst = Path(target_dir) if target_dir else paths["datasets"]
    dst.mkdir(parents=True, exist_ok=True)
    existing_csvs = list(dst.glob("*.csv"))
    if existing_csvs:
        return dst

    src = Path(zip_path)
    if not src.exists():
        raise FileNotFoundError(
            f"Dataset archive not found at '{src}'. Place "
            "Kurnool_Electricity_Distribution_CSV_Tables.zip there or extract CSVs "
            f"into '{dst}'."
        )
    with zipfile.ZipFile(src, "r") as zf:
        zf.extractall(dst)
    logger.info("Extracted %d files from %s to %s", len(zf.namelist()), src, dst)
    return dst


def validate_columns(
    df: pd.DataFrame,
    required_columns: Iterable[str],
    table_name: str,
) -> None:
    """Raise a descriptive ValueError if required columns are missing."""
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        raise ValueError(
            f"Table '{table_name}' is missing required column(s): {missing}. "
            f"Available columns: {list(df.columns)}"
        )


def load_csv(
    filename: str,
    required_columns: Optional[Iterable[str]] = None,
    data_dir: Optional[Path | str] = None,
    dtype: Optional[dict] = None,
) -> pd.DataFrame:
    """Load a CSV file from datasets/original_csv_files with validation."""
    csv_dir = Path(data_dir) if data_dir else get_project_paths()["datasets"]
    filepath = csv_dir / filename
    if not filepath.exists():
        raise FileNotFoundError(
            f"Required CSV file '{filename}' not found in '{csv_dir}'. "
            "Ensure Kurnool_Electricity_Distribution_CSV_Tables.zip is extracted."
        )
    try:
        df = pd.read_csv(filepath, encoding="utf-8", dtype=dtype)
    except Exception as exc:
        raise RuntimeError(f"Failed to read CSV file '{filepath}': {exc}") from exc

    if df.empty:
        logger.warning("Loaded table '%s' is empty (0 rows).", filename)
    if required_columns:
        validate_columns(df, required_columns, filename)
    return df


def classify_utilisation_risk(utilisation_pct: float) -> str:
    """Classify apparent-power utilisation (%) using prototype POL01 thresholds."""
    if pd.isna(utilisation_pct):
        return "UNKNOWN"
    val = float(utilisation_pct)
    if val >= RISK_THRESHOLD_HIGH:
        return "HIGH"
    if val >= RISK_THRESHOLD_MEDIUM:
        return "MEDIUM"
    return "LOW"


def compute_utilisation_pct(load_kva: float | pd.Series, rated_capacity_kva: float | pd.Series):
    """Compute Utilisation (%) = (Load kVA / Rated Capacity kVA) * 100 safely.

    Explicitly enforces kVA-to-kVA apparent-power comparison.
    """
    if isinstance(load_kva, pd.Series) or isinstance(rated_capacity_kva, pd.Series):
        cap = pd.to_numeric(rated_capacity_kva, errors="coerce").replace(0, np.nan)
        val = pd.to_numeric(load_kva, errors="coerce")
        return (val / cap) * 100.0
    cap = float(rated_capacity_kva)
    if cap <= 0 or np.isnan(cap):
        raise ValueError(f"Rated capacity kVA must be positive, got {rated_capacity_kva}")
    return (float(load_kva) / cap) * 100.0


def load_feeder_hourly(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load, validate, deduplicate, and chronologically sort Feeder_Load_Hourly.csv."""
    required = [
        "timestamp_ist",
        "date",
        "hour_ist",
        "day_of_week_0mon",
        "feeder_id",
        "substation_id",
        "load_kw",
        "load_kva",
        "assumed_power_factor",
        "rated_capacity_kva",
        "utilisation_pct",
        "temperature_c",
        "rainfall_mm",
        "holiday_event",
        "data_status",
    ]
    df = load_csv("Feeder_Load_Hourly.csv", required_columns=required, data_dir=data_dir)
    df["timestamp_ist"] = pd.to_datetime(df["timestamp_ist"], errors="coerce")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["timestamp_ist", "feeder_id"]).copy()

    # Sort chronologically per feeder and remove duplicate (feeder_id, timestamp_ist)
    before = len(df)
    df = df.sort_values(["feeder_id", "timestamp_ist"]).drop_duplicates(
        subset=["feeder_id", "timestamp_ist"], keep="last"
    )
    dropped = before - len(df)
    if dropped > 0:
        logger.warning("Dropped %d duplicate feeder hourly records.", dropped)

    # Numeric coercion and safe missing-value handling (past-only forward fill per feeder)
    numeric_cols = [
        "load_kw",
        "load_kva",
        "assumed_power_factor",
        "rated_capacity_kva",
        "utilisation_pct",
        "temperature_c",
        "rainfall_mm",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[numeric_cols] = df.groupby("feeder_id")[numeric_cols].ffill()
    df["holiday_event"] = df["holiday_event"].fillna("None").astype(str)
    df["is_holiday_or_festival"] = (df["holiday_event"] != "None").astype(int)

    # Verify apparent-power consistency where needed
    recomputed_util = compute_utilisation_pct(df["load_kva"], df["rated_capacity_kva"])
    df["utilisation_pct"] = df["utilisation_pct"].fillna(recomputed_util)

    # Drop rows still missing target load_kva after causal ffill
    df = df.dropna(subset=["load_kva"]).reset_index(drop=True)
    return df


def load_dt_telemetry_daily(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load, validate, deduplicate, and sort DT_Telemetry_Daily.csv.

    Note: Deliberately NOT merged with legacy Transformer_Load_Daily.csv.
    """
    required = [
        "date",
        "transformer_id",
        "feeder_id",
        "rated_capacity_kva",
        "assumed_power_factor",
        "energy_kwh",
        "peak_kw",
        "peak_kva",
        "peak_utilisation_pct",
        "peak_hour_ist",
        "temperature_c",
        "risk_label",
        "data_status",
    ]
    df = load_csv("DT_Telemetry_Daily.csv", required_columns=required, data_dir=data_dir)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date", "transformer_id"]).copy()

    before = len(df)
    df = df.sort_values(["transformer_id", "date"]).drop_duplicates(
        subset=["transformer_id", "date"], keep="last"
    )
    if before - len(df) > 0:
        logger.warning("Dropped %d duplicate DT telemetry daily records.", before - len(df))

    numeric_cols = [
        "rated_capacity_kva",
        "assumed_power_factor",
        "energy_kwh",
        "peak_kw",
        "peak_kva",
        "peak_utilisation_pct",
        "peak_hour_ist",
        "temperature_c",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df[numeric_cols] = df.groupby("transformer_id")[numeric_cols].ffill()
    df["peak_utilisation_pct"] = df["peak_utilisation_pct"].fillna(
        compute_utilisation_pct(df["peak_kva"], df["rated_capacity_kva"])
    )
    df = df.dropna(subset=["peak_kva"]).reset_index(drop=True)
    return df


def load_transformers_metadata(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Transformers.csv asset registry."""
    required = [
        "substation_id",
        "feeder_id",
        "transformer_id",
        "rated_capacity_kva",
        "installation_year",
        "asset_condition",
        "network_status",
    ]
    df = load_csv("Transformers.csv", required_columns=required, data_dir=data_dir)
    df["rated_capacity_kva"] = pd.to_numeric(df["rated_capacity_kva"], errors="coerce")
    df["installation_year"] = pd.to_numeric(df["installation_year"], errors="coerce")
    return df


def load_feeders_metadata(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Feeders.csv asset registry."""
    required = [
        "substation_no",
        "feeder_no",
        "rated_capacity_kva",
        "operating_limit_pct",
        "network_status",
    ]
    df = load_csv("Feeders.csv", required_columns=required, data_dir=data_dir)
    df["rated_capacity_kva"] = pd.to_numeric(df["rated_capacity_kva"], errors="coerce")
    df["operating_limit_pct"] = pd.to_numeric(df["operating_limit_pct"], errors="coerce")
    return df


def load_weather_daily(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Weather_Daily.csv and aggregate region-level daily weather metrics."""
    required = [
        "date",
        "area",
        "temperature_c",
        "rainfall_mm",
        "wind_speed_kmph",
        "lightning_reported",
    ]
    df = load_csv("Weather_Daily.csv", required_columns=required, data_dir=data_dir)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for col in ("temperature_c", "rainfall_mm", "wind_speed_kmph"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["lightning_flag"] = (
        df["lightning_reported"].astype(str).str.strip().str.lower().isin(["yes", "true", "1"])
    ).astype(int)
    return df.dropna(subset=["date"]).sort_values(["date", "area"]).reset_index(drop=True)


def load_load_alerts(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load historical Load_Alerts.csv."""
    required = [
        "alert_id",
        "observed_at_ist",
        "transformer_id",
        "feeder_id",
        "utilisation_pct",
        "risk_label",
    ]
    df = load_csv("Load_Alerts.csv", required_columns=required, data_dir=data_dir)
    df["observed_at_ist"] = pd.to_datetime(df["observed_at_ist"], errors="coerce")
    df["utilisation_pct"] = pd.to_numeric(df["utilisation_pct"], errors="coerce")
    return df.sort_values("observed_at_ist").reset_index(drop=True)


def load_maintenance(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Maintenance.csv."""
    required = [
        "maintenance_id",
        "scheduled_or_actual_date",
        "transformer_no",
        "feeder_no",
        "maintenance_type",
        "maintenance_status",
        "findings",
    ]
    df = load_csv("Maintenance.csv", required_columns=required, data_dir=data_dir)
    df["scheduled_or_actual_date"] = pd.to_datetime(
        df["scheduled_or_actual_date"], errors="coerce"
    )
    return df.sort_values("scheduled_or_actual_date").reset_index(drop=True)


def load_field_inspections(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Field_Inspection_Records.csv."""
    required = [
        "inspection_id",
        "source_event_id",
        "asset_id",
        "feeder_id",
        "reported_at_ist",
        "recorded_at_ist",
        "inspection_status",
        "finding",
        "supervisor_approval_status",
        "evidence_id",
    ]
    df = load_csv("Field_Inspection_Records.csv", required_columns=required, data_dir=data_dir)
    df["reported_at_ist"] = pd.to_datetime(df["reported_at_ist"], errors="coerce")
    df["recorded_at_ist"] = pd.to_datetime(df["recorded_at_ist"], errors="coerce")
    return df.sort_values("recorded_at_ist").reset_index(drop=True)


def load_outages_faults(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Outages_Faults.csv."""
    required = [
        "event_id",
        "event_date",
        "area",
        "substation_no",
        "transformer_no",
        "feeder_no",
        "event_type",
        "weather_condition",
        "consumers_affected",
        "duration_minutes",
        "root_cause_status",
        "restoration_status",
    ]
    df = load_csv("Outages_Faults.csv", required_columns=required, data_dir=data_dir)
    df["event_date"] = pd.to_datetime(df["event_date"], errors="coerce")
    df["consumers_affected"] = pd.to_numeric(df["consumers_affected"], errors="coerce")
    df["duration_minutes"] = pd.to_numeric(df["duration_minutes"], errors="coerce")
    return df.sort_values("event_date").reset_index(drop=True)


def load_complaints(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Complaints_500.csv (consumer PII masked: customer_id only, no phone exposed)."""
    required = [
        "complaint_id",
        "complaint_date",
        "area",
        "transformer_no",
        "feeder_no",
        "complaint_category",
        "severity_reported",
        "status",
    ]
    df = load_csv("Complaints_500.csv", required_columns=required, data_dir=data_dir)
    df["complaint_date"] = pd.to_datetime(df["complaint_date"], errors="coerce")
    return df.sort_values("complaint_date").reset_index(drop=True)


def load_evidence_table(data_dir: Optional[Path | str] = None) -> pd.DataFrame:
    """Load Evidence.csv, flagging independent Scenario_F12 fixtures."""
    required = [
        "evidence_id",
        "source_table",
        "source_record_id",
        "related_event_or_case",
        "asset_id",
        "recorded_at_ist",
        "verification_status",
        "evidence_summary",
    ]
    df = load_csv("Evidence.csv", required_columns=required, data_dir=data_dir)
    df["is_scenario_fixture"] = df["source_table"].astype(str).str.startswith("Scenario_F12")
    return df


def chronological_split_by_days(
    df: pd.DataFrame,
    date_col: str,
    test_days: int = 28,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    """Perform strict chronological train/test split reserving the final `test_days`.

    Returns (train_df, test_df, split_cutoff_date).
    """
    if df.empty:
        raise ValueError("Cannot split an empty DataFrame.")
    dates = pd.to_datetime(df[date_col])
    max_date = dates.max().normalize()
    unique_days = dates.dt.normalize().nunique()
    if unique_days <= test_days:
        effective_test_days = max(1, int(round(unique_days * 0.2)))
        logger.warning(
            "Only %d unique days available (requested %d test days). "
            "Using final %d days for testing.",
            unique_days,
            test_days,
            effective_test_days,
        )
        test_days = effective_test_days

    cutoff = max_date - pd.Timedelta(days=test_days - 1)
    train_df = df.loc[dates.dt.normalize() < cutoff].copy()
    test_df = df.loc[dates.dt.normalize() >= cutoff].copy()
    if train_df.empty or test_df.empty:
        raise ValueError(
            f"Chronological split produced empty partition (cutoff={cutoff.date()}, "
            f"train={len(train_df)}, test={len(test_df)})."
        )
    return train_df, test_df, cutoff


def safe_iso(value) -> Optional[str]:
    """Convert timestamp/date/NaT values to clean ISO-8601 strings or None."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if pd.isna(value):
        return None
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    return str(value)


def to_json_safe(obj):
    """Recursively convert NumPy/Pandas scalars and NaNs for strict JSON serialization."""
    if isinstance(obj, dict):
        return {str(k): to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [to_json_safe(v) for v in obj]
    if isinstance(obj, tuple):
        return [to_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return None if (np.isnan(obj) or np.isinf(obj)) else round(float(obj), 6)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, pd.Timestamp):
        return None if pd.isna(obj) else obj.isoformat()
    if obj is pd.NA:
        return None
    try:
        if pd.isna(obj):
            return None
    except (TypeError, ValueError):
        pass
    return obj
