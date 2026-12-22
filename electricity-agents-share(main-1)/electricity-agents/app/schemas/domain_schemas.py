"""Domain schemas for grid assets, telemetry, complaints, outages, crews, and actions."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import (
    ActionType,
    AgentName,
    AssetStatus,
    AssetType,
    ComplaintCategory,
    ComplaintStatus,
    CrewStatus,
    OutageStatus,
    Severity,
    WorkOrderStatus,
)


class Asset(BaseModel):
    asset_id: str
    name: str
    asset_type: AssetType
    zone: str
    parent_asset_id: str | None = None
    rated_capacity_kva: float = Field(gt=0)
    voltage_kv: float = Field(gt=0)
    age_years: float = Field(ge=0)
    customer_count: int = Field(ge=0, default=0)
    critical_loads: list[str] = Field(default_factory=list)
    maintenance_overdue_days: int = Field(ge=0, default=0)
    status: AssetStatus = AssetStatus.ONLINE
    latitude: float
    longitude: float


class TelemetryReading(BaseModel):
    reading_id: int | None = None
    asset_id: str
    timestamp: str
    load_kw: float = Field(ge=0)
    voltage_pu: float = Field(ge=0, le=2.0)
    current_amps: float = Field(ge=0)
    power_factor: float = Field(ge=0.0, le=1.0)
    temperature_c: float = Field(ge=-40.0, le=160.0)
    ambient_temp_c: float = Field(ge=-40.0, le=60.0, default=28.0)
    humidity_pct: float = Field(ge=0.0, le=100.0, default=55.0)
    frequency_hz: float = Field(ge=45.0, le=65.0, default=50.0)
    phase_imbalance_pct: float = Field(ge=0.0, le=100.0, default=1.5)


class Complaint(BaseModel):
    complaint_id: str
    asset_id: str | None = None
    zone: str
    customer_id: str
    category: ComplaintCategory = ComplaintCategory.OTHER
    description: str
    reported_at: str
    priority: Severity = Severity.MEDIUM
    status: ComplaintStatus = ComplaintStatus.OPEN
    has_critical_facility: bool = False
    latitude: float | None = None
    longitude: float | None = None


class ComplaintCreate(BaseModel):
    asset_id: str | None = None
    zone: str = Field(min_length=2, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    category: ComplaintCategory = ComplaintCategory.OTHER
    description: str = Field(min_length=3, max_length=1000)
    priority: Severity | None = None
    has_critical_facility: bool = False
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class Outage(BaseModel):
    outage_id: str
    asset_id: str
    zone: str
    affected_customers: int = Field(ge=0)
    severity: Severity
    status: OutageStatus
    cause: str = "Under investigation"
    started_at: str
    estimated_restoration_at: str | None = None
    restored_at: str | None = None
    assigned_crew_id: str | None = None
    related_complaint_ids: list[str] = Field(default_factory=list)


class Crew(BaseModel):
    crew_id: str
    name: str
    zone: str
    certifications: list[str] = Field(default_factory=list)
    status: CrewStatus = CrewStatus.AVAILABLE
    max_concurrent_jobs: int = Field(ge=1, default=2)
    active_job_count: int = Field(ge=0, default=0)
    shift_ends_at: str | None = None
    latitude: float
    longitude: float


class WorkOrder(BaseModel):
    work_order_id: str
    asset_id: str
    outage_id: str | None = None
    crew_id: str | None = None
    action_type: str
    title: str
    description: str
    severity: Severity
    status: WorkOrderStatus
    required_certifications: list[str] = Field(default_factory=list)
    scheduled_start: str | None = None
    estimated_duration_hours: float = Field(gt=0, default=2.0)
    requires_deenergization: bool = False
    created_at: str
    run_id: str | None = None


class ProposedAction(BaseModel):
    """Structured action proposed by an agent before guard evaluation."""

    action_id: str
    action_type: ActionType
    source_agent: AgentName
    title: str
    description: str
    target_asset_id: str | None = None
    target_crew_id: str | None = None
    target_outage_id: str | None = None
    target_complaint_ids: list[str] = Field(default_factory=list)
    severity: Severity = Severity.MEDIUM
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    risk_score: float = Field(ge=0.0, le=1.0, default=0.2)
    requires_deenergization: bool = False
    required_certifications: list[str] = Field(default_factory=list)
    estimated_duration_hours: float = Field(gt=0, default=2.0)
    parameters: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    blocked: bool = False
    requires_approval: bool = False
    approval_id: str | None = None
    execution_status: str = "proposed"
