"""Async HTTPX client for the independent Multi-Agent & ML service (:8001)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from app.config import Settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AgentClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.base_url = settings.agent_api_url.rstrip("/")

    def _headers(self, request_id: str = "req-main") -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "X-Request-ID": request_id,
        }
        if self.settings.agent_service_token:
            headers["Authorization"] = f"Bearer {self.settings.agent_service_token}"
        return headers

    async def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any] | List[Any]:
        async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
            resp = await client.get(f"{self.base_url}{path}", params=params, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def _post(
        self,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        request_id: str = "req-main",
    ) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
            resp = await client.post(
                f"{self.base_url}{path}",
                json=payload,
                params=params,
                headers=self._headers(request_id),
            )
            resp.raise_for_status()
            return resp.json()

    async def health(self) -> Dict[str, Any]:
        try:
            data = await self._get("/health")
            return data if isinstance(data, dict) else {"status": "ok"}
        except Exception as exc:
            logger.warning("Agent health check failed: %s", type(exc).__name__)
            return {"status": "unreachable", "error": type(exc).__name__}

    # --- Forecasting (correct_datasets trained HistGBR + quantiles) ---
    async def forecast_feeder(
        self,
        feeder_id: str,
        horizon_hours: int = 24,
        temperature_delta_c: float = 0.0,
        request_id: str = "req-fc",
    ) -> Dict[str, Any]:
        return await self._post(
            "/api/v1/correct/forecast/feeder",
            {
                "feeder_id": feeder_id,
                "horizon_hours": horizon_hours,
                "temperature_delta_c": temperature_delta_c,
            },
            request_id=request_id,
        )

    async def forecast_transformer(
        self,
        transformer_id: str,
        horizon_days: int = 7,
        temperature_delta_c: float = 0.0,
        request_id: str = "req-tx",
    ) -> Dict[str, Any]:
        return await self._post(
            "/api/v1/correct/forecast/transformer",
            {
                "transformer_id": transformer_id,
                "horizon_days": horizon_days,
                "temperature_delta_c": temperature_delta_c,
            },
            request_id=request_id,
        )

    async def overload_mitigation(
        self,
        feeder_id: str,
        horizon_hours: int = 24,
        temperature_delta_c: float = 0.0,
        request_id: str = "req-ovl",
    ) -> Dict[str, Any]:
        return await self._post(
            "/api/v1/correct/overload-mitigation",
            {
                "feeder_id": feeder_id,
                "horizon_hours": horizon_hours,
                "temperature_delta_c": temperature_delta_c,
            },
            request_id=request_id,
        )

    # --- Smart Meter Health & Complaints Clustering & F-12 ---
    async def meter_health(self, payload: Optional[Dict[str, Any]] = None, request_id: str = "req-mh") -> Dict[str, Any]:
        return await self._post("/api/v1/correct/meter-health", payload or {}, request_id=request_id)

    async def cluster_complaints(self, feeder_id: Optional[str] = None, request_id: str = "req-cl") -> Dict[str, Any]:
        params = {"feeder_id": feeder_id} if feeder_id else None
        return await self._post("/api/v1/correct/complaints/cluster", params=params, request_id=request_id)

    async def analyze_f12(self, request_id: str = "req-f12") -> Dict[str, Any]:
        return await self._post("/api/v1/correct/scenarios/f12", request_id=request_id)

    async def correct_models(self) -> Dict[str, Any]:
        data = await self._get("/api/v1/correct/models")
        return data if isinstance(data, dict) else {}

    # --- Orchestrator & PS-03 Coordinator ---
    async def run_orchestrator(self, payload: Dict[str, Any], request_id: str = "req-run") -> Dict[str, Any]:
        try:
            return await self._post("/api/v1/runs", payload, request_id=request_id)
        except Exception as exc:
            logger.warning("Agent /api/v1/runs failed (%s)", exc)
            return {
                "status": "unavailable",
                "error": str(exc),
                "warnings": ["Multi-agent service unavailable; complaint saved to DB safely for manual review."],
            }

    async def ps03_coordinate(
        self,
        feeder_id: str,
        transformer_id: Optional[str] = None,
        area: Optional[str] = None,
        horizon_hours: int = 24,
        holiday_event_flag: bool = False,
        required_staff_level: int = 2,
        external_rag_citations: Optional[List[Dict[str, Any]]] = None,
        request_id: str = "req-coord",
    ) -> Dict[str, Any]:
        return await self._post(
            "/api/v1/ps03/coordinate",
            {
                "feeder_id": feeder_id,
                "transformer_id": transformer_id,
                "area": area,
                "horizon_hours": horizon_hours,
                "holiday_event_flag": holiday_event_flag,
                "required_staff_level": required_staff_level,
                "external_rag_citations": external_rag_citations,
            },
            request_id=request_id,
        )

    async def what_if(self, payload: Dict[str, Any], request_id: str = "req-wf") -> Dict[str, Any]:
        return await self._post("/api/v1/what-if", payload, request_id=request_id)

    async def run_evaluations(self) -> Dict[str, Any]:
        data = await self._get("/api/v1/evaluations/run")
        return data if isinstance(data, dict) else {}

    async def list_runs(self, limit: int = 30) -> List[Dict[str, Any]]:
        data = await self._get("/api/v1/runs", params={"limit": limit})
        return data if isinstance(data, list) else []

    async def list_pending_approvals(self) -> List[Dict[str, Any]]:
        data = await self._get("/api/v1/runs/approvals/pending")
        return data if isinstance(data, list) else []

    async def decide_approval(
        self,
        run_id: str,
        approval_id: str,
        decision: str,
        decided_by: str,
        notes: str = "",
        request_id: str = "req-apr",
    ) -> Dict[str, Any]:
        return await self._post(
            f"/api/v1/runs/{run_id}/approvals/{approval_id}",
            {"decision": decision, "decided_by": decided_by, "notes": notes},
            request_id=request_id,
        )
