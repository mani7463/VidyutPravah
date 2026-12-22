"""Typed repository wrapping all SQLite persistence operations."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.connection import get_db
from app.schemas.common import (
    ActionType,
    ApprovalStatus,
    ComplaintStatus,
    CrewStatus,
    OutageStatus,
    Severity,
    WorkOrderStatus,
)
from app.schemas.domain_schemas import (
    Asset,
    Complaint,
    ComplaintCreate,
    Crew,
    Outage,
    TelemetryReading,
    WorkOrder,
)
from app.schemas.guard_schemas import ApprovalRecord


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ElectricityRepository:
    """Data access layer for grid assets, telemetry, complaints, outages, crews, and runs."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path

    # ------------------------------------------------------------------ Assets
    def upsert_asset(self, asset: Asset) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO assets (
                    asset_id, name, asset_type, zone, parent_asset_id,
                    rated_capacity_kva, voltage_kv, age_years, customer_count,
                    critical_loads_json, maintenance_overdue_days, status,
                    latitude, longitude
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    name=excluded.name,
                    asset_type=excluded.asset_type,
                    zone=excluded.zone,
                    parent_asset_id=excluded.parent_asset_id,
                    rated_capacity_kva=excluded.rated_capacity_kva,
                    voltage_kv=excluded.voltage_kv,
                    age_years=excluded.age_years,
                    customer_count=excluded.customer_count,
                    critical_loads_json=excluded.critical_loads_json,
                    maintenance_overdue_days=excluded.maintenance_overdue_days,
                    status=excluded.status,
                    latitude=excluded.latitude,
                    longitude=excluded.longitude
                """,
                (
                    asset.asset_id,
                    asset.name,
                    asset.asset_type.value,
                    asset.zone,
                    asset.parent_asset_id,
                    asset.rated_capacity_kva,
                    asset.voltage_kv,
                    asset.age_years,
                    asset.customer_count,
                    json.dumps(asset.critical_loads),
                    asset.maintenance_overdue_days,
                    asset.status.value,
                    asset.latitude,
                    asset.longitude,
                ),
            )

    def _row_to_asset(self, row: Any) -> Asset:
        return Asset(
            asset_id=row["asset_id"],
            name=row["name"],
            asset_type=row["asset_type"],
            zone=row["zone"],
            parent_asset_id=row["parent_asset_id"],
            rated_capacity_kva=row["rated_capacity_kva"],
            voltage_kv=row["voltage_kv"],
            age_years=row["age_years"],
            customer_count=row["customer_count"],
            critical_loads=json.loads(row["critical_loads_json"]),
            maintenance_overdue_days=row["maintenance_overdue_days"],
            status=row["status"],
            latitude=row["latitude"],
            longitude=row["longitude"],
        )

    def list_assets(self, zone: str | None = None, asset_type: str | None = None) -> list[Asset]:
        clauses: list[str] = []
        params: list[Any] = []
        if zone:
            clauses.append("zone = ?")
            params.append(zone)
        if asset_type:
            clauses.append("asset_type = ?")
            params.append(asset_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM assets {where} ORDER BY asset_type, asset_id",
                params,
            ).fetchall()
        return [self._row_to_asset(r) for r in rows]

    def get_asset(self, asset_id: str) -> Asset | None:
        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        return self._row_to_asset(row) if row else None

    def get_child_assets(self, parent_asset_id: str) -> list[Asset]:
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM assets WHERE parent_asset_id = ? ORDER BY asset_id",
                (parent_asset_id,),
            ).fetchall()
        return [self._row_to_asset(r) for r in rows]

    def get_upstream_chain(self, asset_id: str) -> list[Asset]:
        """Return upstream ancestors starting from the given asset up to the root substation."""
        chain: list[Asset] = []
        seen: set[str] = set()
        current_id: str | None = asset_id
        while current_id and current_id not in seen:
            seen.add(current_id)
            asset = self.get_asset(current_id)
            if not asset:
                break
            chain.append(asset)
            current_id = asset.parent_asset_id
        return chain

    # --------------------------------------------------------------- Telemetry
    def insert_telemetry_batch(self, readings: list[TelemetryReading]) -> int:
        if not readings:
            return 0
        with get_db(self.db_path) as conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO telemetry_readings (
                    asset_id, timestamp, load_kw, voltage_pu, current_amps,
                    power_factor, temperature_c, ambient_temp_c, humidity_pct,
                    frequency_hz, phase_imbalance_pct
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        r.asset_id,
                        r.timestamp,
                        r.load_kw,
                        r.voltage_pu,
                        r.current_amps,
                        r.power_factor,
                        r.temperature_c,
                        r.ambient_temp_c,
                        r.humidity_pct,
                        r.frequency_hz,
                        r.phase_imbalance_pct,
                    )
                    for r in readings
                ],
            )
            return len(readings)

    def get_telemetry(self, asset_id: str, limit: int = 168) -> list[TelemetryReading]:
        """Return the latest `limit` readings in chronological (ascending) order."""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM telemetry_readings
                    WHERE asset_id = ?
                    ORDER BY timestamp DESC
                    LIMIT ?
                ) sub
                ORDER BY timestamp ASC
                """,
                (asset_id, limit),
            ).fetchall()
        return [
            TelemetryReading(
                reading_id=r["reading_id"],
                asset_id=r["asset_id"],
                timestamp=r["timestamp"],
                load_kw=r["load_kw"],
                voltage_pu=r["voltage_pu"],
                current_amps=r["current_amps"],
                power_factor=r["power_factor"],
                temperature_c=r["temperature_c"],
                ambient_temp_c=r["ambient_temp_c"],
                humidity_pct=r["humidity_pct"],
                frequency_hz=r["frequency_hz"],
                phase_imbalance_pct=r["phase_imbalance_pct"],
            )
            for r in rows
        ]

    # -------------------------------------------------------------- Complaints
    def upsert_complaint(self, complaint: Complaint) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO complaints (
                    complaint_id, asset_id, zone, customer_id, category,
                    description, reported_at, priority, status,
                    has_critical_facility, latitude, longitude
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(complaint_id) DO UPDATE SET
                    asset_id=excluded.asset_id,
                    zone=excluded.zone,
                    category=excluded.category,
                    description=excluded.description,
                    priority=excluded.priority,
                    status=excluded.status,
                    has_critical_facility=excluded.has_critical_facility
                """,
                (
                    complaint.complaint_id,
                    complaint.asset_id,
                    complaint.zone,
                    complaint.customer_id,
                    complaint.category.value,
                    complaint.description,
                    complaint.reported_at,
                    complaint.priority.value,
                    complaint.status.value,
                    1 if complaint.has_critical_facility else 0,
                    complaint.latitude,
                    complaint.longitude,
                ),
            )

    def create_complaint(self, payload: ComplaintCreate) -> Complaint:
        complaint = Complaint(
            complaint_id=f"CMP-{uuid.uuid4().hex[:8].upper()}",
            asset_id=payload.asset_id,
            zone=payload.zone,
            customer_id=payload.customer_id,
            category=payload.category,
            description=payload.description,
            reported_at=_utc_now(),
            priority=payload.priority or Severity.MEDIUM,
            status=ComplaintStatus.OPEN,
            has_critical_facility=payload.has_critical_facility,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
        self.upsert_complaint(complaint)
        self.record_audit("create", "complaint", complaint.complaint_id, "api", payload.model_dump())
        return complaint

    def _row_to_complaint(self, row: Any) -> Complaint:
        return Complaint(
            complaint_id=row["complaint_id"],
            asset_id=row["asset_id"],
            zone=row["zone"],
            customer_id=row["customer_id"],
            category=row["category"],
            description=row["description"],
            reported_at=row["reported_at"],
            priority=row["priority"],
            status=row["status"],
            has_critical_facility=bool(row["has_critical_facility"]),
            latitude=row["latitude"],
            longitude=row["longitude"],
        )

    def list_complaints(
        self,
        complaint_ids: list[str] | None = None,
        asset_id: str | None = None,
        include_resolved: bool = True,
    ) -> list[Complaint]:
        clauses: list[str] = []
        params: list[Any] = []
        if complaint_ids:
            placeholders = ",".join("?" for _ in complaint_ids)
            clauses.append(f"complaint_id IN ({placeholders})")
            params.extend(complaint_ids)
        if asset_id:
            clauses.append("asset_id = ?")
            params.append(asset_id)
        if not include_resolved:
            clauses.append("status != ?")
            params.append(ComplaintStatus.RESOLVED.value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM complaints {where} ORDER BY reported_at DESC",
                params,
            ).fetchall()
        return [self._row_to_complaint(r) for r in rows]

    def update_complaint_status(
        self,
        complaint_id: str,
        status: ComplaintStatus,
        priority: Severity | None = None,
    ) -> Complaint | None:
        with get_db(self.db_path) as conn:
            if priority:
                conn.execute(
                    "UPDATE complaints SET status = ?, priority = ? WHERE complaint_id = ?",
                    (status.value, priority.value, complaint_id),
                )
            else:
                conn.execute(
                    "UPDATE complaints SET status = ? WHERE complaint_id = ?",
                    (status.value, complaint_id),
                )
            row = conn.execute(
                "SELECT * FROM complaints WHERE complaint_id = ?", (complaint_id,)
            ).fetchone()
        return self._row_to_complaint(row) if row else None

    # ----------------------------------------------------------------- Outages
    def upsert_outage(self, outage: Outage) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO outages (
                    outage_id, asset_id, zone, affected_customers, severity,
                    status, cause, started_at, estimated_restoration_at,
                    restored_at, assigned_crew_id, related_complaint_ids_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(outage_id) DO UPDATE SET
                    affected_customers=excluded.affected_customers,
                    severity=excluded.severity,
                    status=excluded.status,
                    cause=excluded.cause,
                    estimated_restoration_at=excluded.estimated_restoration_at,
                    restored_at=excluded.restored_at,
                    assigned_crew_id=excluded.assigned_crew_id,
                    related_complaint_ids_json=excluded.related_complaint_ids_json
                """,
                (
                    outage.outage_id,
                    outage.asset_id,
                    outage.zone,
                    outage.affected_customers,
                    outage.severity.value,
                    outage.status.value,
                    outage.cause,
                    outage.started_at,
                    outage.estimated_restoration_at,
                    outage.restored_at,
                    outage.assigned_crew_id,
                    json.dumps(outage.related_complaint_ids),
                ),
            )

    def _row_to_outage(self, row: Any) -> Outage:
        return Outage(
            outage_id=row["outage_id"],
            asset_id=row["asset_id"],
            zone=row["zone"],
            affected_customers=row["affected_customers"],
            severity=row["severity"],
            status=row["status"],
            cause=row["cause"],
            started_at=row["started_at"],
            estimated_restoration_at=row["estimated_restoration_at"],
            restored_at=row["restored_at"],
            assigned_crew_id=row["assigned_crew_id"],
            related_complaint_ids=json.loads(row["related_complaint_ids_json"]),
        )

    def list_outages(self, active_only: bool = False, asset_id: str | None = None) -> list[Outage]:
        clauses: list[str] = []
        params: list[Any] = []
        if active_only:
            clauses.append("status != ?")
            params.append(OutageStatus.RESTORED.value)
        if asset_id:
            clauses.append("asset_id = ?")
            params.append(asset_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM outages {where} ORDER BY started_at DESC",
                params,
            ).fetchall()
        return [self._row_to_outage(r) for r in rows]

    def get_outage(self, outage_id: str) -> Outage | None:
        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM outages WHERE outage_id = ?", (outage_id,)).fetchone()
        return self._row_to_outage(row) if row else None

    # ------------------------------------------------------------------- Crews
    def upsert_crew(self, crew: Crew) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO crews (
                    crew_id, name, zone, certifications_json, status,
                    max_concurrent_jobs, active_job_count, shift_ends_at,
                    latitude, longitude
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(crew_id) DO UPDATE SET
                    name=excluded.name,
                    zone=excluded.zone,
                    certifications_json=excluded.certifications_json,
                    status=excluded.status,
                    max_concurrent_jobs=excluded.max_concurrent_jobs,
                    active_job_count=excluded.active_job_count,
                    shift_ends_at=excluded.shift_ends_at,
                    latitude=excluded.latitude,
                    longitude=excluded.longitude
                """,
                (
                    crew.crew_id,
                    crew.name,
                    crew.zone,
                    json.dumps(crew.certifications),
                    crew.status.value,
                    crew.max_concurrent_jobs,
                    crew.active_job_count,
                    crew.shift_ends_at,
                    crew.latitude,
                    crew.longitude,
                ),
            )

    def _row_to_crew(self, row: Any) -> Crew:
        return Crew(
            crew_id=row["crew_id"],
            name=row["name"],
            zone=row["zone"],
            certifications=json.loads(row["certifications_json"]),
            status=row["status"],
            max_concurrent_jobs=row["max_concurrent_jobs"],
            active_job_count=row["active_job_count"],
            shift_ends_at=row["shift_ends_at"],
            latitude=row["latitude"],
            longitude=row["longitude"],
        )

    def list_crews(self, status: CrewStatus | None = None) -> list[Crew]:
        with get_db(self.db_path) as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM crews WHERE status = ? ORDER BY crew_id",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM crews ORDER BY crew_id").fetchall()
        return [self._row_to_crew(r) for r in rows]

    def get_crew(self, crew_id: str) -> Crew | None:
        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM crews WHERE crew_id = ?", (crew_id,)).fetchone()
        return self._row_to_crew(row) if row else None

    def assign_crew_job(self, crew_id: str) -> Crew | None:
        crew = self.get_crew(crew_id)
        if not crew:
            return None
        new_count = crew.active_job_count + 1
        new_status = CrewStatus.DISPATCHED if new_count > 0 else crew.status
        with get_db(self.db_path) as conn:
            conn.execute(
                "UPDATE crews SET active_job_count = ?, status = ? WHERE crew_id = ?",
                (new_count, new_status.value, crew_id),
            )
        return self.get_crew(crew_id)

    # ------------------------------------------------------------- Work Orders
    def create_work_order(self, order: WorkOrder) -> WorkOrder:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO work_orders (
                    work_order_id, asset_id, outage_id, crew_id, action_type,
                    title, description, severity, status,
                    required_certifications_json, scheduled_start,
                    estimated_duration_hours, requires_deenergization,
                    created_at, run_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order.work_order_id,
                    order.asset_id,
                    order.outage_id,
                    order.crew_id,
                    order.action_type,
                    order.title,
                    order.description,
                    order.severity.value,
                    order.status.value,
                    json.dumps(order.required_certifications),
                    order.scheduled_start,
                    order.estimated_duration_hours,
                    1 if order.requires_deenergization else 0,
                    order.created_at,
                    order.run_id,
                ),
            )
        return order

    def list_work_orders(
        self,
        active_only: bool = False,
        asset_id: str | None = None,
        crew_id: str | None = None,
    ) -> list[WorkOrder]:
        clauses: list[str] = []
        params: list[Any] = []
        if active_only:
            clauses.append("status NOT IN ('completed', 'cancelled')")
        if asset_id:
            clauses.append("asset_id = ?")
            params.append(asset_id)
        if crew_id:
            clauses.append("crew_id = ?")
            params.append(crew_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM work_orders {where} ORDER BY created_at DESC",
                params,
            ).fetchall()
        return [
            WorkOrder(
                work_order_id=r["work_order_id"],
                asset_id=r["asset_id"],
                outage_id=r["outage_id"],
                crew_id=r["crew_id"],
                action_type=r["action_type"],
                title=r["title"],
                description=r["description"],
                severity=r["severity"],
                status=r["status"],
                required_certifications=json.loads(r["required_certifications_json"]),
                scheduled_start=r["scheduled_start"],
                estimated_duration_hours=r["estimated_duration_hours"],
                requires_deenergization=bool(r["requires_deenergization"]),
                created_at=r["created_at"],
                run_id=r["run_id"],
            )
            for r in rows
        ]

    # -------------------------------------------------------------- Agent Runs
    def save_agent_run(
        self,
        run_id: str,
        mode: str,
        status: str,
        overall_severity: str,
        executive_summary: str,
        requested_by: str,
        request_data: dict[str, Any],
        response_data: dict[str, Any],
        pending_approvals_cnt: int,
        conflicts_cnt: int,
        started_at: str,
        completed_at: str | None,
    ) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, mode, status, overall_severity, executive_summary,
                    requested_by, request_json, response_json,
                    pending_approvals_cnt, conflicts_cnt, started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    executive_summary=excluded.executive_summary,
                    response_json=excluded.response_json,
                    pending_approvals_cnt=excluded.pending_approvals_cnt,
                    conflicts_cnt=excluded.conflicts_cnt,
                    completed_at=excluded.completed_at
                """,
                (
                    run_id,
                    mode,
                    status,
                    overall_severity,
                    executive_summary,
                    requested_by,
                    json.dumps(request_data),
                    json.dumps(response_data),
                    pending_approvals_cnt,
                    conflicts_cnt,
                    started_at,
                    completed_at,
                ),
            )

    def list_agent_runs(self, limit: int = 50, status: str | None = None) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT run_id, mode, status, overall_severity, executive_summary,
                           pending_approvals_cnt, conflicts_cnt, started_at, completed_at,
                           requested_by
                    FROM agent_runs WHERE status = ?
                    ORDER BY started_at DESC LIMIT ?
                    """,
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT run_id, mode, status, overall_severity, executive_summary,
                           pending_approvals_cnt, conflicts_cnt, started_at, completed_at,
                           requested_by
                    FROM agent_runs ORDER BY started_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            {
                "run_id": r["run_id"],
                "mode": r["mode"],
                "status": r["status"],
                "overall_severity": r["overall_severity"],
                "executive_summary": r["executive_summary"],
                "pending_approval_count": r["pending_approvals_cnt"],
                "conflict_count": r["conflicts_cnt"],
                "started_at": r["started_at"],
                "completed_at": r["completed_at"],
                "requested_by": r["requested_by"],
            }
            for r in rows
        ]

    def get_agent_run(self, run_id: str) -> dict[str, Any] | None:
        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return None
        return json.loads(row["response_json"])

    def update_run_status(self, run_id: str, new_status: str, pending_count: int) -> None:
        with get_db(self.db_path) as conn:
            row = conn.execute(
                "SELECT response_json FROM agent_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if not row:
                return
            payload = json.loads(row["response_json"])
            payload["status"] = new_status
            approvals = self.list_approvals(run_id=run_id)
            payload["pending_approvals"] = [
                a.model_dump() for a in approvals if a.status == ApprovalStatus.PENDING
            ]
            conn.execute(
                """
                UPDATE agent_runs
                SET status = ?, pending_approvals_cnt = ?, response_json = ?
                WHERE run_id = ?
                """,
                (new_status, pending_count, json.dumps(payload), run_id),
            )

    # --------------------------------------------------------------- Approvals
    def create_approval(self, record: ApprovalRecord) -> ApprovalRecord:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO approval_requests (
                    approval_id, run_id, action_id, action_type, title,
                    reason, policy_rule, severity, risk_score,
                    target_asset_id, target_crew_id, payload_json,
                    status, requested_at, decided_at, decided_by, decision_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.approval_id,
                    record.run_id,
                    record.action_id,
                    record.action_type.value,
                    record.title,
                    record.reason,
                    record.policy_rule,
                    record.severity.value,
                    record.risk_score,
                    record.target_asset_id,
                    record.target_crew_id,
                    json.dumps(record.payload),
                    record.status.value,
                    record.requested_at,
                    record.decided_at,
                    record.decided_by,
                    record.decision_notes,
                ),
            )
        return record

    def _row_to_approval(self, row: Any) -> ApprovalRecord:
        return ApprovalRecord(
            approval_id=row["approval_id"],
            run_id=row["run_id"],
            action_id=row["action_id"],
            action_type=ActionType(row["action_type"]),
            title=row["title"],
            reason=row["reason"],
            policy_rule=row["policy_rule"],
            severity=Severity(row["severity"]),
            risk_score=row["risk_score"],
            target_asset_id=row["target_asset_id"],
            target_crew_id=row["target_crew_id"],
            payload=json.loads(row["payload_json"]),
            status=ApprovalStatus(row["status"]),
            requested_at=row["requested_at"],
            decided_at=row["decided_at"],
            decided_by=row["decided_by"],
            decision_notes=row["decision_notes"],
        )

    def list_approvals(
        self,
        run_id: str | None = None,
        status: ApprovalStatus | None = None,
    ) -> list[ApprovalRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        if status:
            clauses.append("status = ?")
            params.append(status.value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM approval_requests {where} ORDER BY requested_at DESC",
                params,
            ).fetchall()
        return [self._row_to_approval(r) for r in rows]

    def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        with get_db(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        return self._row_to_approval(row) if row else None

    def decide_approval(
        self,
        approval_id: str,
        decision: ApprovalStatus,
        decided_by: str,
        notes: str = "",
    ) -> ApprovalRecord | None:
        now = _utc_now()
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                UPDATE approval_requests
                SET status = ?, decided_at = ?, decided_by = ?, decision_notes = ?
                WHERE approval_id = ?
                """,
                (decision.value, now, decided_by, notes, approval_id),
            )
            row = conn.execute(
                "SELECT * FROM approval_requests WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        return self._row_to_approval(row) if row else None

    # -------------------------------------------------------- Forecast History
    def save_forecast_history(
        self,
        asset_id: str,
        model_version: str,
        horizon_hours: int,
        peak_load_kw: float,
        peak_utilization_pct: float,
        peak_timestamp: str,
        response_data: dict[str, Any],
    ) -> str:
        forecast_id = f"FC-{uuid.uuid4().hex[:10].upper()}"
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO forecast_history (
                    forecast_id, asset_id, model_version, horizon_hours,
                    peak_load_kw, peak_utilization_pct, peak_timestamp,
                    response_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    forecast_id,
                    asset_id,
                    model_version,
                    horizon_hours,
                    peak_load_kw,
                    peak_utilization_pct,
                    peak_timestamp,
                    json.dumps(response_data),
                    _utc_now(),
                ),
            )
        return forecast_id

    def list_forecast_history(
        self, asset_id: str | None = None, limit: int = 25
    ) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if asset_id:
                rows = conn.execute(
                    """
                    SELECT forecast_id, asset_id, model_version, horizon_hours,
                           peak_load_kw, peak_utilization_pct, peak_timestamp, created_at
                    FROM forecast_history WHERE asset_id = ?
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (asset_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT forecast_id, asset_id, model_version, horizon_hours,
                           peak_load_kw, peak_utilization_pct, peak_timestamp, created_at
                    FROM forecast_history ORDER BY created_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    # -------------------------------------------------------------- Audit Logs
    def record_audit(
        self,
        event_type: str,
        entity_type: str,
        entity_id: str | None,
        actor: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        with get_db(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    event_type, entity_type, entity_id, actor, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    entity_type,
                    entity_id,
                    actor,
                    json.dumps(details or {}),
                    _utc_now(),
                ),
            )

    def count_rows(self, table: str) -> int:
        allowed = {
            "assets",
            "telemetry_readings",
            "complaints",
            "outages",
            "crews",
            "work_orders",
            "agent_runs",
            "approval_requests",
        }
        if table not in allowed:
            raise ValueError(f"Unsupported table: {table}")
        with get_db(self.db_path) as conn:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
        return int(row["cnt"]) if row else 0
