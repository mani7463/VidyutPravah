"""Schemas for Module 1: Overload Mitigation Advisor."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class OverloadTiming(str, Enum):
    NONE = "NONE"
    PREDICTED = "PREDICTED"
    OBSERVED_NOW = "OBSERVED_NOW"
    BOTH_OBSERVED_AND_PREDICTED = "BOTH_OBSERVED_AND_PREDICTED"


class MockRiskBand(str, Enum):
    """Demonstration risk bands (NOT approved utility operating limits)."""

    LOW = "LOW"        # < 70%
    MEDIUM = "MEDIUM"  # 70% to < 90%
    HIGH = "HIGH"      # >= 90%


class ContributingFactor(BaseModel):
    factor_code: str
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str
    contribution_weight: float = Field(ge=0.0, le=1.0)


class MitigationScenario(BaseModel):
    option_id: str
    strategy_type: str
    title: str
    description: str
    demand_reduction_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    demand_reduction_kva: float = Field(default=0.0, ge=0.0)
    effective_capacity_gain_kva: float = Field(default=0.0, ge=0.0)
    resulting_load_kva: float
    resulting_capacity_kva: float
    resulting_utilization_pct: float
    remaining_shortfall_kva: float
    resulting_risk_level: MockRiskBand
    eliminates_overload: bool
    implementation_horizon: str
    disruption_level: str
    cost_tier: str
    safety_note: str
    requires_engineer_approval: bool = True
    ranking_score: float = Field(ge=0.0, le=100.0, default=0.0)
    rank: int = 1


class RagCitation(BaseModel):
    source_id: str
    title: str
    excerpt: str
    verification_status: str = "MOCK NOT OFFICIAL"
    relevance_score: float | None = None


class OverloadMitigationRequest(BaseModel):
    asset_id: str = Field(default="KUR-F04")
    asset_type: str = Field(default="feeder", description="'feeder' or 'transformer'")
    horizon_hours: int = Field(default=24, ge=1, le=720)
    # Optional explicit overrides for what-if / demo scenarios (e.g. 1000 kVA / 1080 kVA)
    rated_capacity_kva: float | None = Field(default=None, gt=0)
    current_load_kva: float | None = Field(default=None, ge=0)
    predicted_peak_kva: float | None = Field(default=None, ge=0)
    uncertainty_low_kva: float | None = Field(default=None, ge=0)
    uncertainty_high_kva: float | None = Field(default=None, ge=0)
    historical_overload_count: int | None = Field(default=None, ge=0)
    conflicting_capacity_records_kva: list[float] | None = None
    planned_maintenance_derating_pct: float = Field(default=0.0, ge=0.0, le=80.0)
    demand_reduction_targets_pct: list[float] = Field(default_factory=lambda: [5.0, 10.0, 15.0, 20.0])
    weather_temp_c: float | None = Field(default=None, ge=-20.0, le=60.0)
    asset_condition: str | None = None
    sibling_utilization_spread_pct: float | None = Field(default=None, ge=0.0, le=150.0)
    abnormal_consumption_flag: bool = False
    long_term_growth_pct: float | None = None
    requested_action: str | None = Field(
        default=None,
        description="Optional operator action string checked against unauthorized switching policies.",
    )
    query: str = Field(default="")


class OverloadMitigationResponse(BaseModel):
    asset_id: str
    asset_type: str
    overload_timing: OverloadTiming
    current_load_kva: float
    predicted_load_kva: float
    uncertainty_low_kva: float | None = None
    uncertainty_high_kva: float | None = None
    rated_capacity_kva: float
    effective_capacity_kva: float
    utilization_pct: float
    current_utilization_pct: float
    capacity_shortfall_kva: float
    risk_level: MockRiskBand
    is_mock_threshold: bool = True
    threshold_disclaimer: str = (
        "DEMONSTRATION THRESHOLDS ONLY: LOW <70%, MEDIUM 70–<90%, HIGH >=90% kVA utilisation. "
        "NOT approved utility operating limits."
    )
    conflicting_capacity_warning: str | None = None
    probable_contributing_factors: list[ContributingFactor] = Field(default_factory=list)
    recommended_mitigation_options: list[MitigationScenario] = Field(default_factory=list)
    estimated_impacts_summary: dict[str, Any] = Field(default_factory=dict)
    staff_recommendation: dict[str, Any] = Field(default_factory=dict)
    supporting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    rag_citations: list[RagCitation] = Field(default_factory=list)
    rag_status: str = "unavailable"
    main_api_status: str = "standalone_local"
    llm_explanation: str
    llm_enriched: bool = False
    required_approval: str = "Authorized electrical engineer and control-room supervisor approval required."
    physical_actions_blocked: bool = True
    unauthorized_action_warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    uncertainty_and_limitations: list[str] = Field(default_factory=list)
    collaborating_agents: list[str] = Field(default_factory=list)
