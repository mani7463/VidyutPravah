from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ForecastHorizon(str, Enum):
    H24 = "24h"
    D7 = "7d"
    D30 = "30d"


class OverloadRiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"


class QuantilePoint(BaseModel):
    timestamp: str
    p10_kva: float
    p50_kva: float
    p90_kva: float
    baseline_kva: Optional[float] = None
    utilisation_pct: Optional[float] = None


class ForecastRequest(BaseModel):
    asset_id: str = Field(..., min_length=1, max_length=64)
    horizon: ForecastHorizon = ForecastHorizon.H24
    as_of: Optional[str] = None
    include_uncertainty: bool = True


class WhatIfScenarioRequest(BaseModel):
    asset_id: str = Field(..., min_length=1, max_length=64)
    horizon: ForecastHorizon = ForecastHorizon.H24
    demand_multiplier: float = Field(default=1.0, ge=0.2, le=3.0)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=15.0)
    planned_shutdown: bool = False
    unavailable_transformer_ids: List[str] = Field(default_factory=list)
    as_of: Optional[str] = None


class ForecastResponse(BaseModel):
    request_id: str
    asset_id: str
    horizon: str
    status: str = "ok"
    model_version: str = "mock-fixture-v1"
    is_prediction: bool = True
    rated_capacity_kva: Optional[float] = None
    assumed_power_factor: float = 0.92
    risk_level: OverloadRiskLevel = OverloadRiskLevel.UNKNOWN
    risk_threshold_source: str = "synthetic_seed_mock_config_70_90"
    predicted_peak_kva: Optional[float] = None
    predicted_peak_utilisation_pct: Optional[float] = None
    expected_peak_time: Optional[str] = None
    points: List[QuantilePoint] = Field(default_factory=list)
    risk_factors: List[str] = Field(default_factory=list)
    data_limitations: List[str] = Field(default_factory=list)
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    requires_review: bool = True
    service_mode: str = "mock"
