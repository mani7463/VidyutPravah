"""Thin HTTP client for the independent external RAG FastAPI service.

No vector DB or embeddings live in this repo. When RAG_SERVICE_URL is blank or
unreachable, this client reports `status="unavailable"` cleanly and falls back to
the local mock policy_rules table (always labeled `MOCK NOT OFFICIAL`).
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings
from app.database.kurnool_repository import NetworkRiskRepository

logger = logging.getLogger(__name__)


class RagApiClient:
    """REST adapter for querying approved operating guidelines from the RAG service."""

    def __init__(self, db_path: str | None = None) -> None:
        self.settings = get_settings()
        self.base_url = self.settings.rag_service_url.rstrip("/")
        self.db_path = db_path

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.settings.rag_service_api_key:
            headers["Authorization"] = f"Bearer {self.settings.rag_service_api_key}"
        return headers

    async def retrieve_guidelines(
        self,
        query: str,
        top_k: int = 4,
        fallback_rule_ids: list[str] | None = None,
        agent_name: str = "coordinator_agent",
        category: str | None = None,
        asset_type: str | None = None,
    ) -> dict[str, Any]:
        """Query external RAG API (retrieval-only, NO LLM generation in RAG); gracefully fall back to local mock rules if unavailable."""
        if self.is_configured:
            url = f"{self.base_url}/api/rag/retrieve"
            payload: dict[str, Any] = {
                "question": query,
                "agent": agent_name if agent_name in {"demand_risk_agent", "complaint_agent", "coordinator_agent"} else "coordinator_agent",
                "top_k": top_k,
                "context": {"include_outdated": False},
            }
            if category:
                payload["category"] = category
            if asset_type:
                payload["context"]["asset_type"] = asset_type
            try:
                async with httpx.AsyncClient(
                    timeout=self.settings.rag_service_timeout_seconds
                ) as client:
                    resp = await client.post(
                        url,
                        headers=self._headers(),
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    chunks = data.get("retrieved_chunks") or []
                    cites = data.get("citations") or data.get("documents") or []
                    mapped: list[dict[str, Any]] = []
                    if chunks:
                        for idx, ch in enumerate(chunks[:top_k]):
                            meta = cites[idx] if idx < len(cites) else {}
                            mapped.append(
                                {
                                    "source_id": str(ch.get("chunk_id") or meta.get("document_id") or "RAG"),
                                    "document_id": str(meta.get("document_id") or ""),
                                    "document_name": str(ch.get("source") or meta.get("document_name") or "Operating Guideline"),
                                    "title": f"{ch.get('source') or meta.get('document_name') or 'Document'} — {ch.get('section') or 'General'}",
                                    "category": str(ch.get("category") or meta.get("category") or ""),
                                    "page_number": ch.get("page") if ch.get("page") is not None else meta.get("page_number"),
                                    "section": str(ch.get("section") or meta.get("section") or "General"),
                                    "version": str(ch.get("version") or meta.get("version") or "1.0"),
                                    "draft_status": str(ch.get("draft_status") or meta.get("draft_status") or "unspecified"),
                                    "rule_type": str(ch.get("rule_type") or meta.get("rule_type") or "unspecified"),
                                    "excerpt": str(ch.get("content") or ch.get("excerpt") or ""),
                                    "verification_status": str(ch.get("verification_status") or meta.get("verification_status") or "RAG_RETRIEVED"),
                                    "relevance_score": ch.get("relevance_score", meta.get("relevance_score")),
                                }
                            )
                    else:
                        for d in cites[:top_k]:
                            mapped.append(
                                {
                                    "source_id": str(d.get("source_id") or d.get("document_id") or d.get("id") or "RAG"),
                                    "title": str(d.get("title") or d.get("document_name") or "Operating Guideline"),
                                    "excerpt": str(d.get("excerpt") or d.get("text") or ""),
                                    "verification_status": str(d.get("verification_status") or "RAG_RETRIEVED"),
                                    "relevance_score": d.get("relevance_score", d.get("score")),
                                }
                            )
                    return {
                        "status": "connected" if data.get("evidence_found", bool(mapped)) else "connected_no_evidence",
                        "evidence_found": bool(data.get("evidence_found", bool(mapped))),
                        "warnings": list(data.get("warnings") or []),
                        "citations": mapped,
                    }
            except Exception as exc:
                logger.warning("External RAG API %s unavailable (%s); using local mock rules.", url, exc)
                status = "unavailable_fallback_local_mock"
        else:
            status = "unconfigured_fallback_local_mock"

        # Graceful local mock policy reference (explicitly marked MOCK NOT OFFICIAL)
        citations: list[dict[str, Any]] = []
        try:
            rule_ids = fallback_rule_ids or ["POL01", "POL04", "POL07"]
            rules = NetworkRiskRepository(db_path=self.db_path).get_policy_rules(rule_ids)
            citations = [
                {
                    "source_id": r["rule_id"],
                    "title": r["topic"],
                    "excerpt": r["rule_text"],
                    "verification_status": r["verification_status"],
                    "relevance_score": None,
                }
                for r in rules
            ]
        except Exception:
            citations = []

        return {"status": status, "citations": citations}
