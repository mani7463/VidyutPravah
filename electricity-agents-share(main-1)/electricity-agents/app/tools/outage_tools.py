"""Tools for outage correlation, root-cause tracing, and restoration time estimation."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database.repository import ElectricityRepository
from app.schemas.common import AssetType, OutageStatus, Severity
from app.schemas.domain_schemas import Asset, Outage


class OutageTools:
    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()

    def list_outages(self, active_only: bool = True, asset_id: str | None = None) -> list[Outage]:
        return self.repo.list_outages(active_only=active_only, asset_id=asset_id)

    def get_outage(self, outage_id: str) -> Outage | None:
        return self.repo.get_outage(outage_id)

    def create_outage_record(
        self,
        asset: Asset,
        severity: Severity,
        cause: str,
        related_complaint_ids: list[str] | None = None,
    ) -> Outage:
        etr_hours = self.estimate_restoration_hours(asset, severity)
        now = datetime.now(timezone.utc)
        outage = Outage(
            outage_id=f"OUT-{now.strftime('%Y')}-{uuid.uuid4().hex[:6].upper()}",
            asset_id=asset.asset_id,
            zone=asset.zone,
            affected_customers=asset.customer_count,
            severity=severity,
            status=OutageStatus.DETECTED,
            cause=cause,
            started_at=now.isoformat(),
            estimated_restoration_at=(now + timedelta(hours=etr_hours)).isoformat(),
            related_complaint_ids=related_complaint_ids or [],
        )
        self.repo.upsert_outage(outage)
        self.repo.record_audit("create", "outage", outage.outage_id, "agent", outage.model_dump())
        return outage

    def estimate_restoration_hours(self, asset: Asset, severity: Severity) -> float:
        base_by_type = {
            AssetType.TRANSFORMER: 4.5,
            AssetType.FEEDER: 3.0,
            AssetType.SUBSTATION: 6.0,
        }
        multiplier = {
            Severity.LOW: 0.6,
            Severity.MEDIUM: 0.85,
            Severity.HIGH: 1.0,
            Severity.CRITICAL: 1.35,
        }
        return round(base_by_type.get(asset.asset_type, 3.0) * multiplier[severity], 1)

    def correlate_upstream_root_cause(
        self,
        target_asset_id: str,
        active_outages: list[Outage],
    ) -> dict[str, Any]:
        """Trace upstream assets to detect whether multiple faults share a common feeder/substation."""
        chain = self.repo.get_upstream_chain(target_asset_id)
        chain_ids = [a.asset_id for a in chain]
        upstream_outages = [o for o in active_outages if o.asset_id in chain_ids]

        # If a parent substation/feeder is also impacted, elevate root cause there
        root_asset = chain[0] if chain else None
        if len(upstream_outages) > 1:
            depth_map = {a.asset_id: idx for idx, a in enumerate(chain)}
            deepest = max(upstream_outages, key=lambda o: depth_map.get(o.asset_id, 0))
            root_asset = self.repo.get_asset(deepest.asset_id) or root_asset

        return {
            "upstream_chain": chain_ids,
            "root_cause_asset_id": root_asset.asset_id if root_asset else target_asset_id,
            "root_cause_asset_type": root_asset.asset_type.value if root_asset else "unknown",
            "critical_loads": root_asset.critical_loads if root_asset else [],
            "correlated_outage_ids": [o.outage_id for o in upstream_outages],
        }
