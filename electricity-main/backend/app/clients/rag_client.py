"""Async HTTPX client for the independent RAG service (:8002).

Strictly RETRIEVAL-ONLY (POST /api/rag/retrieve) — never triggers LLM generation inside RAG.
Supplies passages + traceable citations (document, page, section, version, draft_status, rule_type)
directly to Main API and Multi-Agent workflows.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from app.config import Settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Maps user-facing Admin portal labels -> electricity-rag canonical categories
UI_CATEGORY_TO_RAG_CATEGORY = {
    "guidelines": "operating_limits",
    "predictive_measures": "maintenance",
    "procedures": "field_verification",
    "safety": "operating_limits",
    "communication": "communication",
    "feeder_operations": "network_mapping",
    "outage_measurements": "fault_outage",
    # Pass-through canonical RAG categories
    "network_mapping": "network_mapping",
    "operating_limits": "operating_limits",
    "maintenance": "maintenance",
    "fault_outage": "fault_outage",
    "escalation": "escalation",
    "field_verification": "field_verification",
}


class RagClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.base_url = settings.rag_api_url.rstrip("/")

    def _headers(self, request_id: str) -> Dict[str, str]:
        headers = {"X-Request-ID": request_id}
        if self.settings.rag_service_token:
            headers["X-Service-Token"] = self.settings.rag_service_token
        return headers

    async def health(self) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
                resp = await client.get(f"{self.base_url}/api/rag/health")
                resp.raise_for_status()
                return resp.json()
        except Exception as exc:
            logger.warning("RAG health check failed: %s", type(exc).__name__)
            return {"status": "unreachable", "error": type(exc).__name__}

    async def retrieve(
        self,
        question: str,
        agent: str = "coordinator_agent",
        category: Optional[str] = None,
        asset_type: Optional[str] = None,
        asset_id: Optional[str] = None,
        complaint_type: Optional[str] = None,
        additional_notes: Optional[str] = None,
        top_k: int = 5,
        request_id: str = "req-rag",
    ) -> Dict[str, Any]:
        """Call POST /api/rag/retrieve (zero LLM calls inside RAG)."""
        mapped_cat = UI_CATEGORY_TO_RAG_CATEGORY.get(category.lower()) if category else None
        payload: Dict[str, Any] = {
            "question": question if len(question.strip()) >= 3 else f"guidance for {question}",
            "agent": agent if agent in {"demand_risk_agent", "complaint_agent", "coordinator_agent"} else "coordinator_agent",
            "top_k": min(max(int(top_k), 1), 20),
            "context": {
                "include_outdated": False,
            },
        }
        if mapped_cat:
            payload["category"] = mapped_cat
        if asset_type:
            payload["context"]["asset_type"] = asset_type
        if asset_id:
            payload["context"]["asset_id"] = asset_id
        if complaint_type:
            payload["context"]["complaint_type"] = complaint_type
        if additional_notes:
            payload["context"]["additional_notes"] = additional_notes[:480]

        try:
            async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/api/rag/retrieve",
                    json=payload,
                    headers=self._headers(request_id),
                )
                resp.raise_for_status()
                data = resp.json()
                data["service_mode"] = "live"
                return data
        except Exception as exc:
            logger.warning("RAG /api/rag/retrieve failed (%s)", exc)
            return {
                "status": "error",
                "question": question,
                "agent": agent,
                "response_mode": "retrieve",
                "answer": None,
                "evidence_found": False,
                "citations": [],
                "retrieved_chunks": [],
                "warnings": [
                    f"RAG service unavailable ({type(exc).__name__}); no authoritative policy conclusion allowed."
                ],
                "service_mode": "failover",
            }

    async def query_answer(
        self,
        question: str,
        agent: str = "coordinator_agent",
        category: Optional[str] = None,
        asset_type: Optional[str] = None,
        asset_id: Optional[str] = None,
        top_k: int = 5,
        request_id: str = "req-rag-ans",
    ) -> Dict[str, Any]:
        """Call POST /api/rag/query with response_mode='answer' (grounded LLM or document synthesis)."""
        mapped_cat = UI_CATEGORY_TO_RAG_CATEGORY.get(category.lower()) if category else None
        payload: Dict[str, Any] = {
            "question": question if len(question.strip()) >= 3 else f"guidance for {question}",
            "agent": agent if agent in {"demand_risk_agent", "complaint_agent", "coordinator_agent"} else "coordinator_agent",
            "top_k": min(max(int(top_k), 1), 12),
            "response_mode": "answer",
            "context": {"include_outdated": False},
        }
        if mapped_cat:
            payload["category"] = mapped_cat
        if asset_type:
            payload["context"]["asset_type"] = asset_type
        if asset_id:
            payload["context"]["asset_id"] = asset_id

        try:
            async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/api/rag/query",
                    json=payload,
                    headers=self._headers(request_id),
                )
                resp.raise_for_status()
                data = resp.json()
                data["service_mode"] = "live"
                logger.info(
                    "RAG query completed: status=%s evidence=%s chunks=%d warnings=%d",
                    data.get("status"),
                    data.get("evidence_found"),
                    len(data.get("retrieved_chunks") or []),
                    len(data.get("warnings") or []),
                )
                return data
        except httpx.TimeoutException:
            logger.warning("RAG /api/rag/query timed out")
            return {
                "status": "error",
                "evidence_found": False,
                "answer": None,
                "citations": [],
                "retrieved_chunks": [],
                "warnings": ["RAG service timeout"],
                "service_mode": "failover",
            }
        except Exception as exc:
            logger.warning("RAG /api/rag/query failed (%s)", type(exc).__name__)
            return {
                "status": "error",
                "evidence_found": False,
                "answer": None,
                "citations": [],
                "retrieved_chunks": [],
                "warnings": [f"RAG service unavailable ({type(exc).__name__})"],
                "service_mode": "failover",
            }

    async def list_documents(self) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
            resp = await client.get(f"{self.base_url}/api/rag/documents")
            resp.raise_for_status()
            return resp.json()

    async def upload_document(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        category: str,
        tier: str = "demo",
        version: str = "1.0",
        effective_date: Optional[str] = None,
        verification_status: str = "synthetic_demo",
        asset_types: Optional[str] = None,
        force_reingest: bool = False,
        request_id: str = "req-upload",
    ) -> Dict[str, Any]:
        mapped_cat = UI_CATEGORY_TO_RAG_CATEGORY.get(category.lower(), "operating_limits")
        form_data: Dict[str, str] = {
            "category": mapped_cat,
            "tier": tier if tier in {"approved", "demo"} else "demo",
            "version": version,
            "verification_status": verification_status,
            "force_reingest": str(force_reingest).lower(),
        }
        if effective_date:
            form_data["effective_date"] = effective_date
        if asset_types:
            form_data["asset_types"] = asset_types

        files = {"file": (filename, content, content_type or "application/octet-stream")}
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/rag/documents/upload",
                data=form_data,
                files=files,
                headers=self._headers(request_id),
            )
            resp.raise_for_status()
            return resp.json()

    async def delete_document(self, document_id: str, delete_file: bool = False) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.settings.http_timeout_seconds) as client:
            resp = await client.delete(
                f"{self.base_url}/api/rag/documents/{document_id}",
                params={"delete_file": str(delete_file).lower()},
            )
            resp.raise_for_status()
            return resp.json()

    async def ingest_folder(self, categories: Optional[List[str]] = None, force: bool = False) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"force": force}
        if categories:
            payload["categories"] = [
                UI_CATEGORY_TO_RAG_CATEGORY.get(c.lower(), c.lower()) for c in categories
            ]
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/rag/documents/ingest",
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()
