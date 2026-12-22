"""Tools for ranking field crews by distance, certifications, and workload, and creating work orders."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database.repository import ElectricityRepository
from app.schemas.common import CrewStatus, Severity, WorkOrderStatus
from app.schemas.domain_schemas import Asset, Crew, WorkOrder


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return r * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


class StaffTools:
    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()

    def list_crews(self) -> list[Crew]:
        return self.repo.list_crews()

    def list_work_orders(self, active_only: bool = True) -> list[WorkOrder]:
        return self.repo.list_work_orders(active_only=active_only)

    def rank_crews_for_asset(
        self,
        asset: Asset,
        required_certifications: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Score available crews using certification coverage, proximity, zone match, and load."""
        req_certs = set(required_certifications or [])
        crews = self.repo.list_crews()
        ranked: list[dict[str, Any]] = []

        for crew in crews:
            if crew.status == CrewStatus.OFF_SHIFT:
                continue
            has_capacity = crew.active_job_count < crew.max_concurrent_jobs
            distance_km = haversine_km(crew.latitude, crew.longitude, asset.latitude, asset.longitude)
            # Assume 28 km/h urban emergency response speed + 5 min mobilization
            eta_minutes = round(5.0 + (distance_km / 28.0) * 60.0)

            crew_certs = set(crew.certifications)
            if req_certs:
                matched = len(req_certs & crew_certs)
                cert_ratio = matched / len(req_certs)
                missing_certs = sorted(req_certs - crew_certs)
            else:
                cert_ratio = 1.0
                missing_certs = []

            prox_score = max(0.0, 1.0 - (distance_km / 25.0))
            zone_bonus = 0.10 if crew.zone == asset.zone else 0.0
            workload_score = 1.0 - (crew.active_job_count / max(crew.max_concurrent_jobs, 1))
            availability_factor = 1.0 if has_capacity else 0.25

            score = (
                0.45 * cert_ratio
                + 0.28 * prox_score
                + 0.17 * workload_score
                + zone_bonus
            ) * availability_factor
            score = round(min(1.0, max(0.0, score)), 3)

            ranked.append(
                {
                    "crew_id": crew.crew_id,
                    "name": crew.name,
                    "zone": crew.zone,
                    "status": crew.status.value,
                    "has_capacity": has_capacity,
                    "active_job_count": crew.active_job_count,
                    "max_concurrent_jobs": crew.max_concurrent_jobs,
                    "distance_km": round(distance_km, 2),
                    "eta_minutes": eta_minutes,
                    "certifications": crew.certifications,
                    "missing_certifications": missing_certs,
                    "match_score": score,
                }
            )

        ranked.sort(key=lambda item: (item["has_capacity"], not item["missing_certifications"], item["match_score"]), reverse=True)
        return ranked

    def create_dispatch_work_order(
        self,
        asset_id: str,
        crew_id: str | None,
        action_type: str,
        title: str,
        description: str,
        severity: Severity,
        required_certifications: list[str] | None = None,
        outage_id: str | None = None,
        requires_deenergization: bool = False,
        estimated_duration_hours: float = 2.0,
        run_id: str | None = None,
    ) -> WorkOrder:
        order = WorkOrder(
            work_order_id=f"WO-{uuid.uuid4().hex[:8].upper()}",
            asset_id=asset_id,
            outage_id=outage_id,
            crew_id=crew_id,
            action_type=action_type,
            title=title,
            description=description,
            severity=severity,
            status=WorkOrderStatus.ASSIGNED if crew_id else WorkOrderStatus.OPEN,
            required_certifications=required_certifications or [],
            scheduled_start=datetime.now(timezone.utc).isoformat(),
            estimated_duration_hours=estimated_duration_hours,
            requires_deenergization=requires_deenergization,
            created_at=datetime.now(timezone.utc).isoformat(),
            run_id=run_id,
        )
        self.repo.create_work_order(order)
        if crew_id:
            self.repo.assign_crew_job(crew_id)
        self.repo.record_audit("create", "work_order", order.work_order_id, "agent", order.model_dump())
        return order
