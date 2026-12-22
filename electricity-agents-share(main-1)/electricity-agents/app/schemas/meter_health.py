"""Schemas for Module 2: Smart Meter Health Monitoring Agent."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MeterAssessmentCategory(str, Enum):
    NORMAL = "NORMAL"
    USAGE_ANOMALY = "USAGE_ANOMALY"
    DATA_QUALITY_ISSUE = "DATA_QUALITY_ISSUE"
    COMMUNICATION_FAILURE_SUSPECTED = "COMMUNICATION_FAILURE_SUSPECTED"
    NETWORK_OUTAGE_SUSPECTED = "NETWORK_OUTAGE_SUSPECTED"
    METER_FAULT_SUSPECTED = "METER_FAULT_SUSPECTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class SmartMeterReading(BaseModel):
    meter_id: str
    timestamp: str
    voltage_v: float | None = Field(default=None, ge=0.0, le=500.0)
    current_a: float | None = Field(default=None, ge=0.0, le=500.0)
    active_power_kw: float | None = Field(default=None, ge=0.0, le=200.0)
    power_factor: float | None = Field(default=None, ge=0.0, le=1.0)
    cumulative_energy_kwh: float | None = Field(default=None, ge=0.0)
    communication_status: str = "OK"
    diagnostic_error_code: str = "NONE"
    outage_event: bool = False
    historical_consumption_kwh: float | None = Field(default=None, ge=0.0)
    feeder_id: str = "UNKNOWN"
    transformer_id: str = "UNKNOWN"
    temperature_c: float = 29.0
    consumer_category: str = "Residential"


class DiagnosticCheckResult(BaseModel):
    check_name: str
    triggered: bool
    severity: str = "LOW"
    details: str
    metrics: dict[str, Any] = Field(default_factory=dict)


class MeterHealthAssessment(BaseModel):
    meter_id: str
    feeder_id: str
    transformer_id: str
    assessment_category: MeterAssessmentCategory
    anomaly_score: float = Field(ge=0.0, le=1.0)
    expected_consumption_kwh: float | None = None
    observed_consumption_kwh: float | None = None
    prediction_residual_kwh: float | None = None
    triggered_diagnostic_checks: list[DiagnosticCheckResult] = Field(default_factory=list)
    probable_causes: list[str] = Field(default_factory=list)
    supporting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    neighbourhood_correlation: dict[str, Any] = Field(default_factory=dict)
    recommended_next_action: str
    human_verification_required: bool = True
    theft_allegation_blocked: bool = True
    synthetic_disclaimer: str = (
        "SYNTHETIC TELEMETRY / MODEL INFERENCE: Anomaly or suspected fault does NOT "
        "conclusively prove physical meter failure or electricity theft. Authorized "
        "field meter testing is required for confirmation."
    )


class MeterHealthRequest(BaseModel):
    meter_id: str | None = Field(default=None, description="Analyze one meter, or omit to evaluate all fixture meters.")
    transformer_id: str | None = None
    feeder_id: str | None = None
    readings: list[SmartMeterReading] | None = Field(
        default=None,
        description="Optional explicit telemetry readings; defaults to Smart_Meter_Telemetry.csv fixture.",
    )
    include_normal: bool = True
    query: str = ""


class MeterHealthResponse(BaseModel):
    analyzed_meter_count: int
    category_counts: dict[str, int] = Field(default_factory=dict)
    assessments: list[MeterHealthAssessment] = Field(default_factory=list)
    network_outage_clusters: list[dict[str, Any]] = Field(default_factory=list)
    model_metrics: dict[str, Any] = Field(default_factory=dict)
    main_api_status: str = "standalone_local"
    rag_status: str = "unavailable"
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)
    llm_summary: str
    llm_enriched: bool = False
    collaborating_agents: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
