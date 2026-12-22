"""Async client for integrating with your friend's main electricity backend API.

When MAIN_BACKEND_URL is blank (standalone mode), all reads/writes delegate seamlessly
to the local SQLite ElectricityRepository so the agent service works out of the box.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings
from app.database.repository import ElectricityRepository
from app.schemas.common import ComplaintStatus, Severity
from app.schemas.domain_schemas import Asset, Complaint, Crew, Outage, TelemetryReading

logger = logging.getLogger(__name__)


class MainBackendClient:
    """Adapter between agents/tools and either a remote REST backend or local SQLite."""

    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.settings = get_settings()
        self.repo = repo or ElectricityRepository()
        self.base_url = self.settings.main_backend_url.rstrip("/")

    @property
    def is_remote_enabled(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.settings.main_backend_api_key:
            headers["Authorization"] = f"Bearer {self.settings.main_backend_api_key}"
        return headers

    async def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any | None:
        if not self.is_remote_enabled:
            return None
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.main_backend_timeout_seconds
            ) as client:
                resp = await client.get(url, headers=self._headers(), params=params)
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.warning("Remote GET %s failed (%s); falling back to local DB.", url, exc)
            return None

    async def _post_json(self, path: str, payload: dict[str, Any]) -> tuple[bool, Any]:
        if not self.is_remote_enabled:
            return False, "MAIN_BACKEND_URL not configured (standalone mode)"
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.main_backend_timeout_seconds
            ) as client:
                resp = await client.post(url, headers=self._headers(), json=payload)
                resp.raise_for_status()
                return True, resp.json()
        except Exception as exc:
            logger.warning("Remote POST %s failed: %s", url, exc)
            return False, str(exc)

    # ----------------------------------------------------------------- Queries
    async def fetch_assets(self, zone: str | None = None) -> list[Asset]:
        remote = await self._get_json("/api/assets", {"zone": zone} if zone else None)
        if isinstance(remote, list):
            return [Asset(**item) for item in remote]
        return self.repo.list_assets(zone=zone)

    async def fetch_asset(self, asset_id: str) -> Asset | None:
        remote = await self._get_json(f"/api/assets/{asset_id}")
        if isinstance(remote, dict):
            return Asset(**remote)
        return self.repo.get_asset(asset_id)

    async def fetch_telemetry(self, asset_id: str, limit: int = 168) -> list[TelemetryReading]:
        remote = await self._get_json(f"/api/assets/{asset_id}/telemetry", {"limit": limit})
        if isinstance(remote, list):
            return [TelemetryReading(**item) for item in remote]
        return self.repo.get_telemetry(asset_id, limit=limit)

    async def fetch_complaints(
        self,
        complaint_ids: list[str] | None = None,
        asset_id: str | None = None,
        include_resolved: bool = False,
    ) -> list[Complaint]:
        return self.repo.list_complaints(
            complaint_ids=complaint_ids,
            asset_id=asset_id,
            include_resolved=include_resolved,
        )

    async def fetch_outages(self, active_only: bool = True, asset_id: str | None = None) -> list[Outage]:
        return self.repo.list_outages(active_only=active_only, asset_id=asset_id)

    async def fetch_crews(self) -> list[Crew]:
        return self.repo.list_crews()

    # ---------------------------------------------------------------- Mutations
    async def update_complaint(
        self,
        complaint_id: str,
        status: ComplaintStatus,
        priority: Severity | None = None,
    ) -> Complaint | None:
        updated = self.repo.update_complaint_status(complaint_id, status, priority)
        if self.is_remote_enabled and updated:
            await self._post_json(
                f"/api/complaints/{complaint_id}/status",
                {"status": status.value, "priority": priority.value if priority else None},
            )
        return updated

    async def push_agent_run(self, run_summary: dict[str, Any]) -> str:
        """Optionally forward completed orchestrator run summaries to the friend's backend."""
        if not self.is_remote_enabled:
            return "standalone_local"
        ok, _ = await self._post_json("/api/webhooks/agent-runs", run_summary)
        return "synced" if ok else "sync_failed"

    async def fetch_smart_meter_telemetry(
        self,
        meter_id: str | None = None,
        transformer_id: str | None = None,
        feeder_id: str | None = None,
    ) -> tuple[str, list[dict[str, Any]] | None]:
        """Fetch smart-meter telemetry from Main API if configured; returns (status, rows_or_None)."""
        if not self.is_remote_enabled:
            return "standalone_local", None
        params = {
            k: v
            for k, v in {
                "meter_id": meter_id,
                "transformer_id": transformer_id,
                "feeder_id": feeder_id,
            }.items()
            if v
        }
        remote = await self._get_json("/api/internal/meters/telemetry", params)
        if isinstance(remote, list):
            return "connected", remote
        return "unavailable_fallback_local_fixture", None

    async def fetch_asset_mitigation_context(
        self, asset_id: str, asset_type: str = "feeder"
    ) -> tuple[str, dict[str, Any] | None]:
        """Fetch asset capacity, weather, maintenance & historical overloads from Main API."""
        if not self.is_remote_enabled:
            return "standalone_local", None
        remote = await self._get_json(
            f"/api/internal/assets/{asset_id}/mitigation-context",
            {"asset_type": asset_type},
        )
        if isinstance(remote, dict):
            return "connected", remote
        return "unavailable_fallback_local_db", None
