"""Shared enumerations and utility types."""

from __future__ import annotations

from enum import Enum


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskTier(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AssetType(str, Enum):
    SUBSTATION = "substation"
    FEEDER = "feeder"
    TRANSFORMER = "transformer"


class AssetStatus(str, Enum):
    ONLINE = "online"
    DEGRADED = "degraded"
    OVERLOADED = "overloaded"
    OFFLINE = "offline"
    MAINTENANCE = "maintenance"


class ComplaintCategory(str, Enum):
    OUTAGE = "outage"
    VOLTAGE_DROP = "voltage_drop"
    FLICKERING = "flickering"
    SAFETY_HAZARD = "safety_hazard"
    TRANSFORMER_ISSUE = "transformer_issue"
    METER_ISSUE = "meter_issue"
    BILLING = "billing"
    OTHER = "other"


class ComplaintStatus(str, Enum):
    OPEN = "open"
    TRIAGED = "triaged"
    ESCALATED = "escalated"
    LINKED_TO_OUTAGE = "linked_to_outage"
    RESOLVED = "resolved"


class OutageStatus(str, Enum):
    DETECTED = "detected"
    CONFIRMED = "confirmed"
    CREW_ASSIGNED = "crew_assigned"
    IN_PROGRESS = "in_progress"
    RESTORED = "restored"


class CrewStatus(str, Enum):
    AVAILABLE = "available"
    DISPATCHED = "dispatched"
    ON_SITE = "on_site"
    OFF_SHIFT = "off_shift"


class WorkOrderStatus(str, Enum):
    PENDING_APPROVAL = "pending_approval"
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RunStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    PENDING_APPROVAL = "pending_approval"
    BLOCKED = "blocked"
    FAILED = "failed"


class WorkflowMode(str, Enum):
    AUTO = "auto"
    FULL_GRID_CYCLE = "full_grid_cycle"
    COMPLAINT_TRIAGE = "complaint_triage"
    OUTAGE_RESPONSE = "outage_response"
    ASSET_HEALTH_CHECK = "asset_health_check"
    FORECAST_ONLY = "forecast_only"
    FIELD_DISPATCH = "field_dispatch"
    OVERLOAD_MITIGATION = "overload_mitigation"
    METER_HEALTH_ANALYSIS = "meter_health_analysis"


class AgentName(str, Enum):
    ORCHESTRATOR = "orchestrator"
    COMPLAINT = "complaint_agent"
    OUTAGE = "outage_agent"
    FORECASTING = "forecasting_agent"
    ASSET_HEALTH = "asset_health_agent"
    FIELD_COORDINATION = "field_coordination_agent"
    OVERLOAD_MITIGATION_ADVISOR = "overload_mitigation_advisor"
    METER_HEALTH = "meter_health_agent"


class ActionType(str, Enum):
    UPDATE_COMPLAINT_STATUS = "update_complaint_status"
    ESCALATE_COMPLAINT = "escalate_complaint"
    TRIGGER_OUTAGE_INVESTIGATION = "trigger_outage_investigation"
    CREATE_OUTAGE = "create_outage"
    SCHEDULE_INSPECTION = "schedule_inspection"
    LOAD_TRANSFER = "load_transfer"
    CREW_DISPATCH = "crew_dispatch"
    FEEDER_DEENERGIZATION = "feeder_deenergization"
    SUBSTATION_ISOLATION = "substation_isolation"
    EMERGENCY_LOAD_SHED = "emergency_load_shed"
    CRITICAL_PRIORITY_OVERRIDE = "critical_priority_override"


class ConflictType(str, Enum):
    CREW_DOUBLE_BOOKING = "crew_double_booking"
    DUPLICATE_OUTAGE = "duplicate_outage"
    SWITCHING_CONFLICT = "switching_conflict"
    PEAK_LOAD_MAINTENANCE = "peak_load_maintenance"
    CERTIFICATION_GAP = "certification_gap"


SEVERITY_RANK: dict[Severity, int] = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}
