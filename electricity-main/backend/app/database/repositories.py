"""Scoped, bounded repositories over Main-owned PostgreSQL schemas (`core`, `raw`, `demo`).

Built directly against the canonical `correct datasets/` tables.
- No raw SQL exposed to agents or LLMs.
- All shared/internal queries mask consumer and employee personal contacts.
- All list queries enforce bounded pagination.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.models import (
    Administrator,
    AgentRunLog,
    ApprovalRecord,
    AuditLog,
    Complaint,
    Consumer,
    ContingencyAssessment,
    Employee,
    Evidence,
    Feeder,
    FeederHourlyReading,
    FeederTransformerLink,
    FieldInspection,
    LoadAlert,
    MaintenanceOperation,
    MlPrediction,
    NetworkConnection,
    OutageEvent,
    ScenarioRuleTest,
    Substation,
    Task,
    Transformer,
    TransformerDailyReading,
    WeatherCalendar,
)
from app.utils.logging import mask_name, mask_phone


def _clamp(limit: int, max_limit: int = 500) -> int:
    return max(1, min(limit, max_limit))


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


class AuthRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_consumer(self, service_number: str) -> Optional[Consumer]:
        return self.db.scalar(
            select(Consumer).where(func.upper(Consumer.service_number) == service_number.strip().upper())
        )

    def get_employee(self, employee_id: str) -> Optional[Employee]:
        return self.db.scalar(
            select(Employee).where(func.upper(Employee.employee_id) == employee_id.strip().upper())
        )

    def get_admin(self, identifier: str) -> Optional[Administrator]:
        ident = identifier.strip()
        return self.db.scalar(
            select(Administrator).where(
                or_(
                    func.upper(Administrator.admin_id) == ident.upper(),
                    func.lower(Administrator.email) == ident.lower(),
                )
            )
        )


class AssetRepository:
    def __init__(self, db: Session):
        self.db = db

    def count_summary(self) -> Dict[str, int]:
        return {
            "substations": self.db.scalar(select(func.count()).select_from(Substation)) or 0,
            "feeders": self.db.scalar(select(func.count()).select_from(Feeder)) or 0,
            "transformers": self.db.scalar(select(func.count()).select_from(Transformer)) or 0,
            "consumers": self.db.scalar(select(func.count()).select_from(Consumer)) or 0,
            "employees": self.db.scalar(select(func.count()).select_from(Employee)) or 0,
            "complaints": self.db.scalar(select(func.count()).select_from(Complaint)) or 0,
            "open_complaints": self.db.scalar(
                select(func.count()).select_from(Complaint).where(Complaint.status != "RESOLVED")
            ) or 0,
            "outages": self.db.scalar(select(func.count()).select_from(OutageEvent)) or 0,
            "alerts": self.db.scalar(select(func.count()).select_from(LoadAlert)) or 0,
            "maintenance": self.db.scalar(select(func.count()).select_from(MaintenanceOperation)) or 0,
            "tasks": self.db.scalar(select(func.count()).select_from(Task)) or 0,
            "feeder_hourly_readings": self.db.scalar(select(func.count()).select_from(FeederHourlyReading)) or 0,
            "transformer_daily_readings": self.db.scalar(select(func.count()).select_from(TransformerDailyReading)) or 0,
        }

    def list_substations(self) -> List[Dict[str, Any]]:
        rows = self.db.scalars(select(Substation).order_by(Substation.substation_id)).all()
        return [
            {
                "asset_id": r.substation_id,
                "asset_type": "substation",
                "name": r.substation_area,
                "parent_id": None,
                "area": r.substation_area,
                "zone": r.substation_area,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "rated_capacity_kva": None,
                "status": r.status,
                "connected_consumer_count": r.consumer_count,
                "metadata": {
                    "active_feeders": r.active_feeders,
                    "active_transformers": r.active_transformers,
                    "supply_voltage": r.supply_voltage,
                    "data_status": r.data_status,
                },
            }
            for r in rows
        ]

    def list_feeders(self, substation_id: Optional[str] = None) -> List[Dict[str, Any]]:
        stmt = select(Feeder).order_by(Feeder.feeder_id)
        if substation_id:
            stmt = stmt.where(Feeder.substation_id == substation_id)
        rows = self.db.scalars(stmt).all()
        results = []
        for r in rows:
            latest = self.db.scalar(
                select(FeederHourlyReading)
                .where(FeederHourlyReading.feeder_id == r.feeder_id)
                .order_by(FeederHourlyReading.timestamp_ist.desc())
                .limit(1)
            )
            results.append(
                {
                    "asset_id": r.feeder_id,
                    "asset_type": "feeder",
                    "name": r.feeder_name,
                    "parent_id": r.substation_id,
                    "area": r.feeder_name,
                    "zone": r.substation_id,
                    "rated_capacity_kva": r.rated_capacity_kva,
                    "assumed_power_factor": r.assumed_power_factor,
                    "status": r.status,
                    "connected_consumer_count": r.baseline_consumer_count,
                    "latest_load_kva": latest.load_kva if latest else None,
                    "latest_utilisation_pct": latest.utilisation_pct if latest else None,
                    "latest_risk_band": latest.risk_band if latest else None,
                    "latest_timestamp_ist": _iso(latest.timestamp_ist) if latest else None,
                    "metadata": {
                        "nominal_voltage_kv": r.nominal_voltage_kv,
                        "data_status": r.data_status,
                        "is_mock_threshold": True,
                    },
                }
            )
        return results

    def list_transformers(
        self,
        feeder_id: Optional[str] = None,
        substation_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        stmt = select(Transformer).order_by(Transformer.transformer_id)
        if feeder_id:
            stmt = stmt.where(Transformer.primary_feeder_id == feeder_id)
        if substation_id:
            stmt = stmt.where(Transformer.substation_id == substation_id)
        rows = self.db.scalars(stmt).all()
        results = []
        for r in rows:
            latest = self.db.scalar(
                select(TransformerDailyReading)
                .where(TransformerDailyReading.transformer_id == r.transformer_id)
                .order_by(TransformerDailyReading.reading_date.desc())
                .limit(1)
            )
            results.append(
                {
                    "asset_id": r.transformer_id,
                    "asset_type": "transformer",
                    "name": r.transformer_id,
                    "parent_id": r.primary_feeder_id,
                    "substation_id": r.substation_id,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "rated_capacity_kva": r.rated_capacity_kva,
                    "assumed_power_factor": 0.92,
                    "status": r.status,
                    "connected_consumer_count": r.consumer_count,
                    "latest_peak_kva": latest.peak_kva if latest else None,
                    "latest_utilisation_pct": latest.peak_utilisation_pct if latest else None,
                    "latest_risk_band": latest.risk_band if latest else None,
                    "latest_date": latest.reading_date.isoformat() if latest else None,
                    "metadata": {
                        "secondary_voltage_kv": r.secondary_voltage_kv,
                        "installation_year": r.installation_year,
                        "oil_temp_c": latest.estimated_oil_temperature_c if latest else None,
                        "secondary_voltage_v": latest.secondary_voltage_v if latest else None,
                        "data_status": r.data_status,
                    },
                }
            )
        return results

    def list_assets(
        self,
        asset_type: Optional[str] = None,
        zone: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        if asset_type in (None, "substation"):
            results.extend(self.list_substations())
        if asset_type in (None, "feeder"):
            results.extend(self.list_feeders())
        if asset_type in (None, "transformer"):
            results.extend(self.list_transformers())
        if zone:
            z = zone.lower()
            results = [
                r for r in results
                if z in str(r.get("area") or "").lower()
                or z in str(r.get("zone") or "").lower()
                or z in str(r.get("parent_id") or "").lower()
            ]
        return results[: _clamp(limit)]

    def get_asset_by_id(self, asset_id: str) -> Optional[Dict[str, Any]]:
        aid = asset_id.strip()
        feeder = self.db.scalar(select(Feeder).where(Feeder.feeder_id == aid))
        if feeder:
            dts = self.db.scalars(
                select(Transformer).where(Transformer.primary_feeder_id == feeder.feeder_id)
            ).all()
            latest = self.db.scalar(
                select(FeederHourlyReading)
                .where(FeederHourlyReading.feeder_id == feeder.feeder_id)
                .order_by(FeederHourlyReading.timestamp_ist.desc())
                .limit(1)
            )
            return {
                "asset_id": feeder.feeder_id,
                "asset_type": "feeder",
                "name": feeder.feeder_name,
                "parent_id": feeder.substation_id,
                "area": feeder.feeder_name,
                "rated_capacity_kva": feeder.rated_capacity_kva,
                "assumed_power_factor": feeder.assumed_power_factor,
                "status": feeder.status,
                "connected_consumer_count": feeder.baseline_consumer_count,
                "latest_load_kva": latest.load_kva if latest else None,
                "latest_utilisation_pct": latest.utilisation_pct if latest else None,
                "latest_risk_band": latest.risk_band if latest else None,
                "metadata": {
                    "nominal_voltage_kv": feeder.nominal_voltage_kv,
                    "child_transformers": [d.transformer_id for d in dts],
                    "data_status": feeder.data_status,
                },
            }

        dt = self.db.scalar(select(Transformer).where(Transformer.transformer_id == aid))
        if dt:
            latest = self.db.scalar(
                select(TransformerDailyReading)
                .where(TransformerDailyReading.transformer_id == dt.transformer_id)
                .order_by(TransformerDailyReading.reading_date.desc())
                .limit(1)
            )
            return {
                "asset_id": dt.transformer_id,
                "asset_type": "transformer",
                "name": dt.transformer_id,
                "parent_id": dt.primary_feeder_id,
                "area": dt.substation_id,
                "rated_capacity_kva": dt.rated_capacity_kva,
                "assumed_power_factor": 0.92,
                "status": dt.status,
                "connected_consumer_count": dt.consumer_count,
                "latitude": dt.latitude,
                "longitude": dt.longitude,
                "latest_peak_kva": latest.peak_kva if latest else None,
                "latest_utilisation_pct": latest.peak_utilisation_pct if latest else None,
                "latest_risk_band": latest.risk_band if latest else None,
                "metadata": {
                    "secondary_voltage_kv": dt.secondary_voltage_kv,
                    "installation_year": dt.installation_year,
                    "data_status": dt.data_status,
                },
            }

        sub = self.db.scalar(select(Substation).where(Substation.substation_id == aid))
        if sub:
            return {
                "asset_id": sub.substation_id,
                "asset_type": "substation",
                "name": sub.substation_area,
                "parent_id": None,
                "area": sub.substation_area,
                "latitude": sub.latitude,
                "longitude": sub.longitude,
                "rated_capacity_kva": None,
                "status": sub.status,
                "connected_consumer_count": sub.consumer_count,
                "metadata": {
                    "active_feeders": sub.active_feeders,
                    "active_transformers": sub.active_transformers,
                    "supply_voltage": sub.supply_voltage,
                },
            }
        return None

    def get_feeder_telemetry(self, feeder_id: str, limit: int = 168) -> List[Dict[str, Any]]:
        rows = self.db.scalars(
            select(FeederHourlyReading)
            .where(FeederHourlyReading.feeder_id == feeder_id)
            .order_by(FeederHourlyReading.timestamp_ist.desc())
            .limit(_clamp(limit, 720))
        ).all()
        rows.reverse()
        return [
            {
                "asset_id": r.feeder_id,
                "feeder_id": r.feeder_id,
                "timestamp": _iso(r.timestamp_ist),
                "reading_date": r.reading_date.isoformat() if r.reading_date else None,
                "load_kw": r.load_kw,
                "load_kva": r.load_kva,
                "energy_kwh": r.energy_kwh,
                "utilisation_pct": r.utilisation_pct,
                "risk_band": r.risk_band,
                "assumed_pf": r.assumed_power_factor,
                "temperature_c": r.temperature_c,
                "rainfall_mm": r.rainfall_mm,
                "local_event_flag": r.local_event_flag,
                "day_type": r.day_type,
            }
            for r in rows
        ]

    def get_dt_telemetry(self, transformer_id: str, limit: int = 90) -> List[Dict[str, Any]]:
        rows = self.db.scalars(
            select(TransformerDailyReading)
            .where(TransformerDailyReading.transformer_id == transformer_id)
            .order_by(TransformerDailyReading.reading_date.desc())
            .limit(_clamp(limit, 365))
        ).all()
        rows.reverse()
        return [
            {
                "asset_id": r.transformer_id,
                "transformer_id": r.transformer_id,
                "date": r.reading_date.isoformat(),
                "energy_kwh": r.energy_kwh,
                "peak_kw": r.peak_kw,
                "peak_kva": r.peak_kva,
                "peak_hour_ist": r.peak_hour_ist,
                "peak_utilisation_pct": r.peak_utilisation_pct,
                "risk_band": r.risk_band,
                "oil_temp_c": r.estimated_oil_temperature_c,
                "secondary_voltage_v": r.secondary_voltage_v,
                "assumed_pf": r.assumed_power_factor,
            }
            for r in rows
        ]

    def get_mitigation_context(self, asset_id: str, asset_type: str = "feeder") -> Dict[str, Any]:
        asset = self.get_asset_by_id(asset_id)
        if not asset:
            return {}
        alerts = self.db.scalars(
            select(LoadAlert)
            .where(
                or_(
                    LoadAlert.feeder_id == asset_id,
                    LoadAlert.transformer_id == asset_id,
                )
            )
            .order_by(LoadAlert.generated_at_ist.desc())
            .limit(20)
        ).all()
        maint = self.db.scalars(
            select(MaintenanceOperation)
            .where(
                or_(
                    MaintenanceOperation.feeder_id == asset_id,
                    MaintenanceOperation.transformer_id == asset_id,
                )
            )
            .limit(10)
        ).all()
        connections = self.db.scalars(
            select(NetworkConnection).where(
                or_(
                    NetworkConnection.from_asset_id == asset_id,
                    NetworkConnection.to_asset_id == asset_id,
                )
            )
        ).all()
        contingencies = self.db.scalars(
            select(ContingencyAssessment).where(
                ContingencyAssessment.failed_asset_id == asset_id
            )
        ).all()
        return {
            "asset": asset,
            "recent_alerts": [
                {
                    "alert_id": a.alert_id,
                    "severity": a.severity,
                    "alert_type": a.alert_type,
                    "description": a.description,
                    "status": a.alert_status,
                }
                for a in alerts
            ],
            "maintenance_plans": [
                {
                    "maintenance_id": m.maintenance_id,
                    "type": m.maintenance_type,
                    "status": m.status,
                    "coverage_area": m.coverage_area,
                    "start_at_ist": _iso(m.start_at_ist),
                    "end_at_ist": _iso(m.end_at_ist),
                }
                for m in maint
            ],
            "network_connections": [
                {
                    "from_asset_id": c.from_asset_id,
                    "to_asset_id": c.to_asset_id,
                    "connection_type": c.connection_type,
                    "normally_open_status": c.normally_open_status,
                    "approved_transfer": c.approved_transfer,
                    "maximum_transfer_capacity_kva": c.maximum_transfer_capacity_kva,
                }
                for c in connections
            ],
            "contingency_assessments": [
                {
                    "alternative_asset_id": ca.alternative_asset_id,
                    "spare_capacity_kva": ca.spare_capacity_kva,
                    "proposed_transfer_kva": ca.proposed_transfer_kva,
                    "assessment_result": ca.assessment_result,
                    "engineer_approval_status": ca.engineer_approval_status,
                }
                for ca in contingencies
            ],
        }

    def get_risk_breakdown(self) -> Dict[str, Any]:
        feeder_latest = self.db.execute(
            select(FeederHourlyReading.risk_band, func.count())
            .group_by(FeederHourlyReading.risk_band)
        ).all()
        lang_counts = self.db.execute(
            select(Complaint.language, func.count()).group_by(Complaint.language)
        ).all()
        status_counts = self.db.execute(
            select(Complaint.status, func.count()).group_by(Complaint.status)
        ).all()
        alert_counts = self.db.execute(
            select(LoadAlert.severity, func.count()).group_by(LoadAlert.severity)
        ).all()
        return {
            "telemetry_risk_bands": {str(k or "UNKNOWN"): int(v) for k, v in feeder_latest},
            "complaints_by_language": {str(k or "Unknown"): int(v) for k, v in lang_counts},
            "complaints_by_status": {str(k or "OPEN"): int(v) for k, v in status_counts},
            "alerts_by_severity": {str(k or "UNKNOWN"): int(v) for k, v in alert_counts},
        }


class ConsumerRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_masked(
        self,
        query: Optional[str] = None,
        feeder_id: Optional[str] = None,
        transformer_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        stmt = select(Consumer)
        if feeder_id:
            stmt = stmt.where(Consumer.baseline_feeder_id == feeder_id)
        if transformer_id:
            stmt = stmt.where(Consumer.transformer_id == transformer_id)
        if query:
            p = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Consumer.service_number.ilike(p),
                    Consumer.area.ilike(p),
                    Consumer.transformer_id.ilike(p),
                    Consumer.baseline_feeder_id.ilike(p),
                    Consumer.consumer_category.ilike(p),
                )
            )
        rows = self.db.scalars(stmt.order_by(Consumer.service_number).limit(_clamp(limit, 400))).all()
        return [self.to_masked_dict(r) for r in rows]

    def get_by_service_number(self, service_number: str) -> Optional[Consumer]:
        return self.db.scalar(select(Consumer).where(Consumer.service_number == service_number))

    @staticmethod
    def to_masked_dict(row: Consumer) -> Dict[str, Any]:
        return {
            "service_number": row.service_number,
            "customer_id": row.service_number,
            "masked_name": row.masked_name or mask_name(row.name),
            "masked_contact": mask_phone(row.mobile_number),
            "substation_id": row.substation_id,
            "feeder_id": row.baseline_feeder_id,
            "transformer_id": row.transformer_id,
            "area": row.area,
            "consumer_category": row.consumer_category,
            "connection_phase": row.connection_phase,
            "sanctioned_load_kw": row.sanctioned_load_kw,
            "connection_status": row.connection_status,
            "latitude": row.latitude,
            "longitude": row.longitude,
        }


class ComplaintRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_complaints(
        self,
        query: Optional[str] = None,
        status: Optional[str] = None,
        feeder_id: Optional[str] = None,
        service_number: Optional[str] = None,
        area: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        stmt = select(Complaint)
        if status and status.upper() != "ALL":
            stmt = stmt.where(func.upper(Complaint.status) == status.strip().upper())
        if feeder_id:
            stmt = stmt.where(Complaint.feeder_id == feeder_id)
        if service_number:
            stmt = stmt.where(Complaint.service_number == service_number)
        if area:
            stmt = stmt.where(Complaint.area.ilike(f"%{area}%"))
        if query:
            p = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Complaint.complaint_id.ilike(p),
                    Complaint.service_number.ilike(p),
                    Complaint.complaint_text.ilike(p),
                    Complaint.landmark.ilike(p),
                    Complaint.area.ilike(p),
                    Complaint.feeder_id.ilike(p),
                    Complaint.transformer_id.ilike(p),
                )
            )
        rows = self.db.scalars(
            stmt.order_by(Complaint.reported_at_ist.desc()).limit(_clamp(limit, 500))
        ).all()
        return [self.serialize(r) for r in rows]

    def get_by_id(self, complaint_id: str) -> Optional[Complaint]:
        return self.db.scalar(select(Complaint).where(Complaint.complaint_id == complaint_id))

    def save(self, complaint: Complaint) -> Complaint:
        self.db.add(complaint)
        self.db.commit()
        self.db.refresh(complaint)
        return complaint

    @staticmethod
    def serialize(r: Complaint) -> Dict[str, Any]:
        return {
            "complaint_id": r.complaint_id,
            "service_number": r.service_number,
            "substation_id": r.substation_id,
            "feeder_id": r.feeder_id,
            "transformer_id": r.transformer_id,
            "event_id": r.event_id,
            "candidate_event_id": r.candidate_event_id,
            "link_status": r.link_status,
            "area": r.area,
            "landmark": r.landmark,
            "latitude": r.latitude,
            "longitude": r.longitude,
            "category": r.category,
            "language": r.language,
            "complaint_text": r.complaint_text,
            "priority": r.priority,
            "status": r.status,
            "assigned_employee_id": r.assigned_employee_id,
            "rag_context": r.rag_context_json,
            "agent_analysis": r.agent_analysis_json,
            "reported_at_ist": _iso(r.reported_at_ist),
            "updated_at_ist": _iso(r.updated_at_ist),
            "resolved_at_ist": _iso(r.resolved_at_ist),
            "data_status": r.data_status,
        }


class OutageRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_outages(
        self,
        feeder_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        stmt = select(OutageEvent)
        if feeder_id:
            stmt = stmt.where(OutageEvent.feeder_id == feeder_id)
        if status:
            stmt = stmt.where(OutageEvent.restoration_status == status)
        rows = self.db.scalars(
            stmt.order_by(OutageEvent.reported_at_ist.desc()).limit(_clamp(limit, 500))
        ).all()
        return [self.serialize(r) for r in rows]

    def get_by_id(self, event_id: str) -> Optional[OutageEvent]:
        return self.db.scalar(select(OutageEvent).where(OutageEvent.event_id == event_id))

    def get_matching_authorized_inspection(
        self, event_id: str, inspection_id: Optional[str] = None
    ) -> Optional[FieldInspection]:
        stmt = select(FieldInspection).where(
            FieldInspection.event_id == event_id,
            FieldInspection.authorized_confirmation.is_(True),
            FieldInspection.approval_status == "approved",
        )
        if inspection_id:
            stmt = stmt.where(FieldInspection.inspection_id == inspection_id)
        return self.db.scalar(stmt)

    @staticmethod
    def serialize(r: OutageEvent) -> Dict[str, Any]:
        return {
            "event_id": r.event_id,
            "reported_at_ist": _iso(r.reported_at_ist),
            "substation_id": r.substation_id,
            "feeder_id": r.feeder_id,
            "transformer_id": r.transformer_id,
            "area": r.area,
            "event_type": r.event_type,
            "affected_consumer_count": r.affected_consumer_count,
            "duration_minutes": r.duration_minutes,
            "outage_confirmation": r.outage_confirmation,
            "restoration_status": r.restoration_status,
            "verified_by_employee_id": r.verified_by_employee_id,
            "last_verified_at_ist": _iso(r.last_verified_at_ist),
            "verification_state": r.verification_state,
            "field_note": r.field_note,
            "data_status": r.data_status,
        }


class EmployeeRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_employees(
        self,
        substation_id: Optional[str] = None,
        available_only: bool = False,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        stmt = select(Employee).order_by(Employee.employee_id)
        if substation_id:
            stmt = stmt.where(Employee.substation_id == substation_id)
        if available_only:
            stmt = stmt.where(Employee.availability_status == "AVAILABLE")
        rows = self.db.scalars(stmt.limit(_clamp(limit))).all()

        ss_map = {
            s.substation_id: s.substation_area
            for s in self.db.scalars(select(Substation)).all()
        }
        # Aggregate live complaint & task workload per employee
        cmp_rows = self.db.execute(
            select(Complaint.assigned_employee_id, Complaint.status)
        ).all()
        cmp_stats: Dict[str, Dict[str, int]] = {}
        for emp_id, st in cmp_rows:
            if not emp_id:
                continue
            bucket = cmp_stats.setdefault(emp_id, {"total": 0, "active": 0, "resolved": 0})
            bucket["total"] += 1
            if str(st or "").upper() == "RESOLVED":
                bucket["resolved"] += 1
            else:
                bucket["active"] += 1

        task_rows = self.db.execute(select(Task.assigned_employee_id, Task.status)).all()
        task_stats: Dict[str, Dict[str, int]] = {}
        for emp_id, st in task_rows:
            if not emp_id:
                continue
            bucket = task_stats.setdefault(emp_id, {"total": 0, "active": 0, "completed": 0})
            bucket["total"] += 1
            if str(st or "").upper() in {"COMPLETED", "RESOLVED", "CLOSED"}:
                bucket["completed"] += 1
            else:
                bucket["active"] += 1

        results: List[Dict[str, Any]] = []
        for r in rows:
            cs = cmp_stats.get(r.employee_id, {"total": 0, "active": 0, "resolved": 0})
            ts = task_stats.get(r.employee_id, {"total": 0, "active": 0, "completed": 0})
            active_load = cs["active"] + ts["active"]
            workload_level = "HIGH" if active_load >= 10 else ("MEDIUM" if active_load >= 4 else "LOW")
            results.append(
                {
                    "employee_id": r.employee_id,
                    "staff_id": r.employee_id,
                    "name": r.name,
                    "masked_contact": mask_phone(r.phone),
                    "substation_id": r.substation_id,
                    "substation_area": ss_map.get(r.substation_id or "", r.substation_id),
                    "role": r.role,
                    "qualification_level": r.qualification_level,
                    "availability_status": r.availability_status,
                    "shift": r.shift,
                    "assigned_complaints": cs["total"],
                    "active_complaints": cs["active"],
                    "resolved_complaints": cs["resolved"],
                    "assigned_tasks": ts["total"],
                    "active_tasks": ts["active"],
                    "completed_tasks": ts["completed"],
                    "active_workload": active_load,
                    "workload_level": workload_level,
                    "data_status": r.data_status,
                }
            )
        return results


class OperationsRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_alerts(self, severity: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        stmt = select(LoadAlert).order_by(LoadAlert.generated_at_ist.desc())
        if severity:
            stmt = stmt.where(func.upper(LoadAlert.severity) == severity.upper())
        rows = self.db.scalars(stmt.limit(_clamp(limit))).all()
        return [
            {
                "alert_id": r.alert_id,
                "alert_type": r.alert_type,
                "severity": r.severity,
                "feeder_id": r.feeder_id,
                "transformer_id": r.transformer_id,
                "description": r.description,
                "generated_at_ist": _iso(r.generated_at_ist),
                "alert_status": r.alert_status,
                "reviewed_by": r.reviewed_by,
            }
            for r in rows
        ]

    def list_maintenance(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self.db.scalars(
            select(MaintenanceOperation).order_by(MaintenanceOperation.start_at_ist.desc()).limit(_clamp(limit))
        ).all()
        return [
            {
                "source_record_id": r.source_record_id,
                "record_type": r.record_type,
                "maintenance_id": r.maintenance_id,
                "substation_id": r.substation_id,
                "transformer_id": r.transformer_id,
                "feeder_id": r.feeder_id,
                "start_at_ist": _iso(r.start_at_ist),
                "end_at_ist": _iso(r.end_at_ist),
                "coverage_area": r.coverage_area,
                "maintenance_type": r.maintenance_type,
                "status": r.status,
                "linked_event_id": r.linked_event_id,
                "assigned_employee_id": r.assigned_employee_id,
                "priority": r.priority,
                "verification_status": r.verification_status,
            }
            for r in rows
        ]

    def list_evidence(self, asset_id: Optional[str] = None, event_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        stmt = select(Evidence)
        if asset_id:
            stmt = stmt.where(Evidence.linked_asset_id == asset_id)
        if event_id:
            stmt = stmt.where(Evidence.linked_event_id == event_id)
        rows = self.db.scalars(stmt.limit(_clamp(limit))).all()
        return [
            {
                "evidence_id": r.evidence_id,
                "evidence_type": r.evidence_type,
                "evidence_status": r.evidence_status,
                "linked_asset_id": r.linked_asset_id,
                "linked_event_id": r.linked_event_id,
                "evidence_note": r.evidence_note,
                "is_synthetic": r.is_synthetic,
            }
            for r in rows
        ]

    def list_tasks(self, assigned_employee_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        stmt = select(Task)
        if assigned_employee_id:
            stmt = stmt.where(Task.assigned_employee_id == assigned_employee_id)
        rows = self.db.scalars(stmt.order_by(Task.created_at_ist.desc()).limit(_clamp(limit))).all()
        return [
            {
                "task_id": r.task_id,
                "substation_id": r.substation_id,
                "issue": r.issue,
                "status": r.status,
                "assigned_employee_id": r.assigned_employee_id,
                "service_number": r.service_number,
                "asset_id": r.asset_id,
                "priority": r.priority,
                "created_at_ist": _iso(r.created_at_ist),
                "approved_by": r.approved_by,
            }
            for r in rows
        ]

    def list_audit_logs(self, limit: int = 60) -> List[Dict[str, Any]]:
        rows = self.db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(_clamp(limit))).all()
        return [
            {
                "id": r.id,
                "request_id": r.request_id,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "details": r.details,
                "created_at": _iso(r.created_at),
            }
            for r in rows
        ]

    def list_demo_scenarios(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self.db.scalars(select(ScenarioRuleTest).limit(_clamp(limit))).all()
        return [
            {
                "source_record_id": r.source_record_id,
                "scenario_id": r.scenario_id,
                "test_id": r.test_id,
                "category": r.category,
                "payload": r.payload,
            }
            for r in rows
        ]

    def log_audit(
        self,
        actor_id: str,
        actor_role: str,
        action: str,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
        details: Optional[dict] = None,
        request_id: Optional[str] = None,
    ) -> None:
        self.db.add(
            AuditLog(
                request_id=request_id,
                actor_id=actor_id,
                actor_role=actor_role,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details,
            )
        )
        self.db.commit()

    def record_agent_run(self, run_id: str, mode: Optional[str], status: Optional[str], summary: dict) -> None:
        existing = self.db.get(AgentRunLog, run_id)
        if existing:
            existing.status = status
            existing.summary = summary
        else:
            self.db.add(AgentRunLog(run_id=run_id, mode=mode, status=status, summary=summary))
        self.db.commit()

    def record_approval(
        self,
        approval_id: str,
        target_type: str,
        target_id: str,
        requested_action: str,
        decision: str,
        reviewer_id: str,
        reviewer_role: str,
        evidence_ids: Optional[list] = None,
        rationale: Optional[str] = None,
    ) -> ApprovalRecord:
        rec = ApprovalRecord(
            approval_id=approval_id,
            target_type=target_type,
            target_id=target_id,
            requested_action=requested_action,
            decision=decision,
            reviewer_id=reviewer_id,
            reviewer_role=reviewer_role,
            evidence_ids=evidence_ids or [],
            rationale=rationale,
            decided_at=datetime.now(timezone.utc),
        )
        self.db.add(rec)
        self.db.commit()
        self.db.refresh(rec)
        return rec
