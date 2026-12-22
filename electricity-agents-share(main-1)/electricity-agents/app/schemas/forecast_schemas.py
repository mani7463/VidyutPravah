"""Schemas for ML demand forecasting, anomaly detection, and overload risk."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import RiskTier, Severity


class DemandForecastRequest(BaseModel):
    asset_id: str = Field(default="SUB-NORTH-01")
    horizon_hours: int = Field(default=24, ge=1, le=168)
    start_timestamp: str | None = Field(
        default=None,
        description="ISO-8601 start time. Defaults to the latest telemetry timestamp + 1h.",
    )
    ambient_temp_forecast_c: list[float] | None = Field(
        default=None,
        description="Optional hourly ambient temperature forecast (°C).",
    )
    humidity_pct: float = Field(default=55.0, ge=0.0, le=100.0)


class DemandForecastPoint(BaseModel):
    timestamp: str
    horizon_step: int
    predicted_load_kw: float
    lower_bound_kw: float
    upper_bound_kw: float
    utilization_pct: float
    upper_utilization_pct: float
    ambient_temp_c: float


class DemandForecastResponse(BaseModel):
    asset_id: str
    asset_name: str
    rated_capacity_kva: float
    model_version: str
    generated_at: str
    horizon_hours: int
    points: list[DemandForecastPoint]
    peak_load_kw: float
    peak_utilization_pct: float
    peak_timestamp: str
    average_load_kw: float
    min_headroom_kw: float
    sustained_high_load_hours: int
    confidence_note: str


class TelemetryPointInput(BaseModel):
    timestamp: str
    load_kw: float = Field(ge=0)
    voltage_pu: float = Field(ge=0, le=2.0)
    current_amps: float = Field(ge=0)
    power_factor: float = Field(ge=0.0, le=1.0)
    temperature_c: float = Field(ge=-40.0, le=160.0)
    frequency_hz: float = Field(default=50.0, ge=45.0, le=65.0)
    phase_imbalance_pct: float = Field(default=1.5, ge=0.0, le=100.0)


class AnomalyDetectionRequest(BaseModel):
    asset_id: str
    readings: list[TelemetryPointInput] | None = Field(
        default=None,
        description="Optional explicit readings. If omitted, recent readings from DB are analyzed.",
    )
    threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    limit: int = Field(default=48, ge=1, le=500)


class AnomalyItem(BaseModel):
    timestamp: str
    is_anomaly: bool
    anomaly_score: float = Field(ge=0.0, le=1.0)
    severity: Severity
    primary_drivers: list[str] = Field(default_factory=list)
    diagnosis: str
    values: dict[str, float] = Field(default_factory=dict)


class AnomalyDetectionResponse(BaseModel):
    asset_id: str
    model_version: str
    analyzed_count: int
    anomaly_count: int
    anomaly_rate: float
    threshold_used: float
    max_anomaly_score: float
    anomalies: list[AnomalyItem]
    all_points: list[AnomalyItem] = Field(default_factory=list)


class OverloadRiskRequest(BaseModel):
    asset_id: str
    horizon_hours: int = Field(default=24, ge=1, le=168)
    current_utilization_pct: float | None = Field(default=None, ge=0.0, le=200.0)
    forecast_peak_utilization_pct: float | None = Field(default=None, ge=0.0, le=250.0)
    ambient_temp_c: float | None = Field(default=None, ge=-40.0, le=60.0)
    oil_temp_c: float | None = Field(default=None, ge=-40.0, le=160.0)
    power_factor: float | None = Field(default=None, ge=0.0, le=1.0)
    load_growth_rate_pct: float | None = Field(default=None, ge=-50.0, le=100.0)
    sustained_high_load_hours: int | None = Field(default=None, ge=0, le=168)
    recent_anomaly_count: int | None = Field(default=None, ge=0, le=100)


class OverloadRiskResponse(BaseModel):
    asset_id: str
    asset_name: str
    model_version: str
    evaluated_at: str
    overload_probability: float = Field(ge=0.0, le=1.0)
    risk_tier: RiskTier
    estimated_time_to_overload_hours: float | None = None
    top_risk_factors: list[str] = Field(default_factory=list)
    feature_snapshot: dict[str, float] = Field(default_factory=dict)
    recommended_action: str


class ModelArtifactInfo(BaseModel):
    model_name: str
    algorithm: str
    version: str
    loaded: bool
    artifact_path: str
    trained_at: str | None = None
    training_samples: int = 0
    metrics: dict[str, float] = Field(default_factory=dict)
    feature_names: list[str] = Field(default_factory=list)


class ModelsStatusResponse(BaseModel):
    models_dir: str
    all_loaded: bool
    models: list[ModelArtifactInfo]


class TrainModelsRequest(BaseModel):
    samples_multiplier: float = Field(default=1.0, ge=0.25, le=3.0)
    seed: int = Field(default=42, ge=0, le=100000)


class TrainModelsResponse(BaseModel):
    trained_at: str
    duration_ms: float
    models: list[ModelArtifactInfo]
    metadata: dict[str, Any] = Field(default_factory=dict)
