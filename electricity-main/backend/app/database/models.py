"""Unified SQLAlchemy 2.x ORM models for Main-owned schemas (`raw`, `core`, `demo`).

Built directly from the canonical `correct datasets/` schema:
- `raw`  / Main  : import batches, source catalog provenance
- `core` / Main  : auth accounts (hashed passwords!), substations, feeders, transformers,
                   topology links, consumers, employees, weather, hourly feeder telemetry,
                   daily DT telemetry, outages, complaints (+ RAG & Agent enrichments),
                   evidence, load alerts, maintenance, tasks, inspections, approvals, audit logs
- `demo` / Main  : isolated F-12 scenario, F-12 complaints, and 25 PS-03 evaluation test cases
- `ai`   / Agent : reserved for electricity-agents (NOT declared here)
- `rag`  / RAG   : owned by electricity-rag (pgvector rag.documents & rag.document_chunks)
"""

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


# ---------------------------------------------------------------------------
# Schema: raw (provenance & ingestion audit)
# ---------------------------------------------------------------------------
class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = {"schema": "raw"}

    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seed_version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="started")
    row_counts: Mapped[Optional[dict]] = mapped_column(JSON)
    warnings: Mapped[Optional[list]] = mapped_column(JSON)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class SourceCatalog(Base):
    __tablename__ = "source_catalog"
    __table_args__ = {"schema": "raw"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_id: Mapped[Optional[str]] = mapped_column(String(64))
    source_name: Mapped[Optional[str]] = mapped_column(String(255))
    url_or_reference: Mapped[Optional[str]] = mapped_column(Text)
    source_scope: Mapped[Optional[str]] = mapped_column(Text)
    useful_attributes: Mapped[Optional[str]] = mapped_column(Text)
    use_in_this_dataset: Mapped[Optional[str]] = mapped_column(Text)
    raw_data_imported: Mapped[Optional[str]] = mapped_column(Text)
    source_rows: Mapped[Optional[str]] = mapped_column(Text)


# ---------------------------------------------------------------------------
# Schema: core (canonical operational data & auth accounts)
# ---------------------------------------------------------------------------
class Administrator(Base):
    __tablename__ = "administrators"
    __table_args__ = {"schema": "core"}

    admin_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(160), unique=True)
    phone: Mapped[Optional[str]] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="ADMIN")
    account_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class Substation(Base):
    __tablename__ = "substations"
    __table_args__ = {"schema": "core"}

    substation_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    substation_area: Mapped[str] = mapped_column(String(128), nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    active_feeders: Mapped[Optional[int]] = mapped_column(Integer)
    active_transformers: Mapped[Optional[int]] = mapped_column(Integer)
    consumer_count: Mapped[Optional[int]] = mapped_column(Integer)
    supply_voltage: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class Feeder(Base):
    __tablename__ = "feeders"
    __table_args__ = {"schema": "core"}

    feeder_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    feeder_name: Mapped[str] = mapped_column(String(128), nullable=False)
    substation_id: Mapped[str] = mapped_column(
        ForeignKey("core.substations.substation_id"), nullable=False, index=True
    )
    rated_capacity_kva: Mapped[float] = mapped_column(Float, nullable=False)
    nominal_voltage_kv: Mapped[Optional[float]] = mapped_column(Float)
    baseline_consumer_count: Mapped[Optional[int]] = mapped_column(Integer)
    assumed_power_factor: Mapped[float] = mapped_column(Float, nullable=False, default=0.92)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    data_status: Mapped[Optional[str]] = mapped_column(String(128))


class Transformer(Base):
    __tablename__ = "transformers"
    __table_args__ = {"schema": "core"}

    transformer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    substation_id: Mapped[str] = mapped_column(
        ForeignKey("core.substations.substation_id"), nullable=False, index=True
    )
    primary_feeder_id: Mapped[str] = mapped_column(
        ForeignKey("core.feeders.feeder_id"), nullable=False, index=True
    )
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    rated_capacity_kva: Mapped[float] = mapped_column(Float, nullable=False)
    secondary_voltage_kv: Mapped[Optional[float]] = mapped_column(Float)
    consumer_count: Mapped[Optional[int]] = mapped_column(Integer)
    installation_year: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    data_status: Mapped[Optional[str]] = mapped_column(String(128))


class FeederTransformerLink(Base):
    __tablename__ = "feeder_transformer_links"
    __table_args__ = (
        UniqueConstraint("transformer_id", "feeder_id", "link_type", name="uq_ft_link"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transformer_id: Mapped[str] = mapped_column(
        ForeignKey("core.transformers.transformer_id"), nullable=False, index=True
    )
    feeder_id: Mapped[str] = mapped_column(
        ForeignKey("core.feeders.feeder_id"), nullable=False, index=True
    )
    substation_id: Mapped[Optional[str]] = mapped_column(String(32))
    link_type: Mapped[str] = mapped_column(String(32), nullable=False, default="PRIMARY")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approval_status: Mapped[Optional[str]] = mapped_column(String(64))


class NetworkConnection(Base):
    __tablename__ = "network_connections"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(96), unique=True)
    from_asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    to_asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    connection_type: Mapped[Optional[str]] = mapped_column(String(64))
    normally_open_status: Mapped[Optional[str]] = mapped_column(String(64))
    approved_transfer: Mapped[Optional[str]] = mapped_column(String(64))
    maximum_transfer_capacity_kva: Mapped[Optional[float]] = mapped_column(Float)
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class ContingencyAssessment(Base):
    __tablename__ = "contingency_assessments"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(96), unique=True)
    failed_asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    alternative_asset_id: Mapped[Optional[str]] = mapped_column(String(64))
    current_load_kva: Mapped[Optional[float]] = mapped_column(Float)
    spare_capacity_kva: Mapped[Optional[float]] = mapped_column(Float)
    proposed_transfer_kva: Mapped[Optional[float]] = mapped_column(Float)
    topology_check: Mapped[Optional[str]] = mapped_column(String(64))
    protection_check: Mapped[Optional[str]] = mapped_column(String(64))
    assessment_result: Mapped[Optional[str]] = mapped_column(String(128))
    engineer_approval_status: Mapped[Optional[str]] = mapped_column(String(64))


class Consumer(Base):
    __tablename__ = "consumers"
    __table_args__ = {"schema": "core"}

    service_number: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    masked_name: Mapped[str] = mapped_column(String(160), nullable=False)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(64))
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    substation_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("core.substations.substation_id"), index=True
    )
    transformer_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("core.transformers.transformer_id"), index=True
    )
    baseline_feeder_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("core.feeders.feeder_id"), index=True
    )
    area: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    consumer_category: Mapped[Optional[str]] = mapped_column(String(64))
    connection_phase: Mapped[Optional[str]] = mapped_column(String(32))
    sanctioned_load_kw: Mapped[Optional[float]] = mapped_column(Float)
    connection_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = {"schema": "core"}

    employee_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(64))
    substation_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("core.substations.substation_id"), index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    qualification_level: Mapped[str] = mapped_column(String(16), nullable=False, default="L1")
    availability_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="AVAILABLE"
    )
    shift: Mapped[Optional[str]] = mapped_column(String(32))
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class WeatherCalendar(Base):
    __tablename__ = "weather_calendar"
    __table_args__ = (
        UniqueConstraint("substation_id", "weather_date", name="uq_weather_ss_date"),
        Index("ix_weather_date", "weather_date"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    weather_date: Mapped[date] = mapped_column(Date, nullable=False)
    substation_id: Mapped[str] = mapped_column(
        ForeignKey("core.substations.substation_id"), nullable=False
    )
    temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    rainfall_mm: Mapped[Optional[float]] = mapped_column(Float)
    local_event_flag: Mapped[Optional[int]] = mapped_column(Integer)
    day_type: Mapped[Optional[str]] = mapped_column(String(32))
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class FeederHourlyReading(Base):
    __tablename__ = "feeder_hourly_readings"
    __table_args__ = (
        UniqueConstraint("feeder_id", "timestamp_ist", name="uq_feeder_hourly_ts"),
        Index("ix_feeder_hourly_feeder_ts", "feeder_id", "timestamp_ist"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(128))
    feeder_id: Mapped[str] = mapped_column(
        ForeignKey("core.feeders.feeder_id"), nullable=False
    )
    substation_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    timestamp_ist: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reading_date: Mapped[Optional[date]] = mapped_column(Date, index=True)
    load_kw: Mapped[Optional[float]] = mapped_column(Float)
    load_kva: Mapped[Optional[float]] = mapped_column(Float)
    energy_kwh: Mapped[Optional[float]] = mapped_column(Float)
    assumed_power_factor: Mapped[float] = mapped_column(Float, nullable=False, default=0.92)
    utilisation_pct: Mapped[Optional[float]] = mapped_column(Float)
    risk_band: Mapped[Optional[str]] = mapped_column(String(16), index=True)
    temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    rainfall_mm: Mapped[Optional[float]] = mapped_column(Float)
    local_event_flag: Mapped[Optional[int]] = mapped_column(Integer)
    day_type: Mapped[Optional[str]] = mapped_column(String(32))
    split: Mapped[Optional[str]] = mapped_column(String(16))
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class TransformerDailyReading(Base):
    __tablename__ = "transformer_daily_readings"
    __table_args__ = (
        UniqueConstraint("transformer_id", "reading_date", name="uq_dt_daily_date"),
        Index("ix_dt_daily_dt_date", "transformer_id", "reading_date"),
        {"schema": "core"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(128))
    transformer_id: Mapped[str] = mapped_column(
        ForeignKey("core.transformers.transformer_id"), nullable=False
    )
    feeder_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    substation_id: Mapped[Optional[str]] = mapped_column(String(32))
    reading_date: Mapped[date] = mapped_column(Date, nullable=False)
    energy_kwh: Mapped[Optional[float]] = mapped_column(Float)
    peak_kw: Mapped[Optional[float]] = mapped_column(Float)
    peak_kva: Mapped[Optional[float]] = mapped_column(Float)
    peak_hour_ist: Mapped[Optional[str]] = mapped_column(String(64))
    peak_utilisation_pct: Mapped[Optional[float]] = mapped_column(Float)
    assumed_power_factor: Mapped[float] = mapped_column(Float, nullable=False, default=0.92)
    risk_band: Mapped[Optional[str]] = mapped_column(String(16), index=True)
    estimated_oil_temperature_c: Mapped[Optional[float]] = mapped_column(Float)
    secondary_voltage_v: Mapped[Optional[float]] = mapped_column(Float)
    split: Mapped[Optional[str]] = mapped_column(String(16))
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class MlPrediction(Base):
    __tablename__ = "ml_predictions"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(128), unique=True)
    asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    forecast_for_ist: Mapped[Optional[str]] = mapped_column(String(64))
    model_name: Mapped[Optional[str]] = mapped_column(String(128))
    model_version: Mapped[Optional[str]] = mapped_column(String(64))
    prediction_type: Mapped[Optional[str]] = mapped_column(String(64))
    predicted_load_kva: Mapped[Optional[float]] = mapped_column(Float)
    rated_capacity_kva: Mapped[Optional[float]] = mapped_column(Float)
    predicted_utilisation_pct: Mapped[Optional[float]] = mapped_column(Float)
    risk_band: Mapped[Optional[str]] = mapped_column(String(16))
    confidence_or_uncertainty: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OutageEvent(Base):
    __tablename__ = "outages"
    __table_args__ = {"schema": "core"}

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    reported_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    substation_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    feeder_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    transformer_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    area: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, default="UNKNOWN")
    affected_consumer_count: Mapped[Optional[int]] = mapped_column(Integer)
    duration_minutes: Mapped[Optional[int]] = mapped_column(Integer)
    outage_confirmation: Mapped[Optional[str]] = mapped_column(String(64))
    restoration_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="UNVERIFIED", index=True
    )
    verified_by_employee_id: Mapped[Optional[str]] = mapped_column(String(32))
    last_verified_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    verification_state: Mapped[Optional[str]] = mapped_column(String(64))
    field_note: Mapped[Optional[str]] = mapped_column(Text)
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = {"schema": "core"}

    complaint_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    service_number: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    substation_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    feeder_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    transformer_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    event_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    candidate_event_id: Mapped[Optional[str]] = mapped_column(String(64))
    link_status: Mapped[Optional[str]] = mapped_column(String(64))
    area: Mapped[Optional[str]] = mapped_column(String(128), index=True)
    landmark: Mapped[Optional[str]] = mapped_column(String(160))
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="English")
    complaint_text: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", index=True)
    assigned_employee_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    # Centralized RAG context + Multi-Agent triage outputs persisted for traceability
    rag_context_json: Mapped[Optional[dict]] = mapped_column(JSON)
    agent_analysis_json: Mapped[Optional[dict]] = mapped_column(JSON)
    reported_at_ist: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at_ist: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    resolved_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    data_status: Mapped[Optional[str]] = mapped_column(String(64), default="LIVE_APP")


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = {"schema": "core"}

    evidence_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    evidence_type: Mapped[Optional[str]] = mapped_column(String(64))
    evidence_status: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    linked_asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    linked_event_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    evidence_note: Mapped[Optional[str]] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LoadAlert(Base):
    __tablename__ = "load_alerts"
    __table_args__ = {"schema": "core"}

    alert_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    alert_type: Mapped[Optional[str]] = mapped_column(String(64))
    severity: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    feeder_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    transformer_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    description: Mapped[Optional[str]] = mapped_column(Text)
    generated_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    alert_status: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(64))


class MaintenanceOperation(Base):
    __tablename__ = "maintenance_operations"
    __table_args__ = {"schema": "core"}

    source_record_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    record_type: Mapped[str] = mapped_column(String(64), nullable=False)
    maintenance_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    substation_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    transformer_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    feeder_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    start_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    end_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    coverage_area: Mapped[Optional[str]] = mapped_column(String(160))
    maintenance_type: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    linked_event_id: Mapped[Optional[str]] = mapped_column(String(64))
    assigned_employee_id: Mapped[Optional[str]] = mapped_column(String(32))
    priority: Mapped[Optional[str]] = mapped_column(String(32))
    verification_status: Mapped[Optional[str]] = mapped_column(String(64))
    data_status: Mapped[Optional[str]] = mapped_column(String(64))


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = {"schema": "core"}

    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    substation_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    issue: Mapped[str] = mapped_column(Text, nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float)
    longitude: Mapped[Optional[float]] = mapped_column(Float)
    consumer_mobile_masked: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", index=True)
    assigned_employee_id: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    service_number: Mapped[Optional[str]] = mapped_column(String(64))
    asset_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="MEDIUM")
    created_at_ist: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    approved_by: Mapped[Optional[str]] = mapped_column(String(64))


class FieldInspection(Base):
    __tablename__ = "inspections"
    __table_args__ = {"schema": "core"}

    inspection_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    asset_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    employee_id: Mapped[Optional[str]] = mapped_column(String(32))
    inspected_at_ist: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    findings: Mapped[Optional[str]] = mapped_column(Text)
    authorized_confirmation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    evidence_id: Mapped[Optional[str]] = mapped_column(String(96))


class ApprovalRecord(Base):
    __tablename__ = "approvals"
    __table_args__ = {"schema": "core"}

    approval_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    requested_action: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    reviewer_id: Mapped[Optional[str]] = mapped_column(String(64))
    reviewer_role: Mapped[Optional[str]] = mapped_column(String(32))
    evidence_ids: Mapped[Optional[list]] = mapped_column(JSON)
    rationale: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = {"schema": "core"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(64))
    entity_id: Mapped[Optional[str]] = mapped_column(String(64))
    details: Mapped[Optional[dict]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class AgentRunLog(Base):
    __tablename__ = "agent_run_logs"
    __table_args__ = {"schema": "core"}

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    mode: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[Optional[str]] = mapped_column(String(32))
    summary: Mapped[Optional[dict]] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------------------
# Schema: demo (isolated F-12 judge fixture & evaluation test cases)
# ---------------------------------------------------------------------------
class ScenarioRuleTest(Base):
    __tablename__ = "scenarios_rules_tests"
    __table_args__ = {"schema": "demo"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_record_id: Mapped[Optional[str]] = mapped_column(String(96), unique=True)
    scenario_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    test_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    category: Mapped[Optional[str]] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
