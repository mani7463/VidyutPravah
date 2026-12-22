"""Complaints routes with live DB persistence + Centralized RAG retrieval + Multi-Agent triage.

Flow when a Consumer submits a complaint:
1. Persist complaint immediately in PostgreSQL `core.complaints` (status = OPEN).
2. Gather the specific meter's hierarchy (service_number, feeder_id, transformer_id, substation_id, area).
3. Query Centralized RAG (`POST /api/rag/retrieve` — NO LLM generation in RAG!) using
   both the complaint text AND the meter/asset metadata against admin-ingested documents.
4. Pass the retrieved RAG citations + complaint context to Multi-Agent Service (:8001)
   for evidence-backed triage & coordination (never auto-dispatches or claims restoration!).
5. Persist `rag_context_json`, `agent_analysis_json`, and priority back into PostgreSQL so
   Consumer, Employee, and Admin dashboards reflect live status instantly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.clients.agent_client import AgentClient
from app.clients.rag_client import RagClient
from app.database.models import Complaint
from app.database.repositories import (
    AssetRepository,
    ComplaintRepository,
    ConsumerRepository,
    OperationsRepository,
)
from app.dependencies import (
    get_agent_client,
    get_current_user,
    get_db,
    get_optional_user,
    get_rag_client,
    get_request_id,
    require_roles,
)

router = APIRouter(prefix="/complaints", tags=["Complaints"])


class ComplaintSubmitRequest(BaseModel):
    service_number: Optional[str] = None
    category: str = Field(..., min_length=2, max_length=64)
    complaint_text: str = Field(..., min_length=5, max_length=2000)
    landmark: Optional[str] = Field(default=None, max_length=160)
    language: str = Field(default="English", max_length=32)
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class ComplaintStatusPatch(BaseModel):
    status: str = Field(..., min_length=2, max_length=32)
    priority: Optional[str] = None
    assigned_employee_id: Optional[str] = None
    note: Optional[str] = None


@router.get("/mine", response_model=List[Dict[str, Any]])
def list_my_complaints(
    user: Dict[str, Any] = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return ComplaintRepository(db).list_complaints(service_number=user["sub"], limit=200)


@router.get("", response_model=List[Dict[str, Any]])
def list_complaints(
    q: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    feeder_id: Optional[str] = None,
    area: Optional[str] = None,
    limit: int = Query(default=150, ge=1, le=500),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Admin sees all complaints; Staff strictly see only their own assigned complaints."""
    repo = ComplaintRepository(db)
    if user["role"] == "employee":
        rows = repo.list_complaints(
            query=q, status=status_filter, feeder_id=feeder_id, area=area, limit=500
        )
        return [r for r in rows if r.get("assigned_employee_id") == user["sub"]][:limit]
    return repo.list_complaints(
        query=q, status=status_filter, feeder_id=feeder_id, area=area, limit=limit
    )


@router.post("", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    payload: ComplaintSubmitRequest,
    request_id: str = Depends(get_request_id),
    user: Optional[Dict[str, Any]] = Depends(get_optional_user),
    db: Session = Depends(get_db),
    rag_client: RagClient = Depends(get_rag_client),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    # Resolve consumer & meter context from JWT or explicit service_number
    service_number = payload.service_number
    if user and user.get("role") == "customer":
        service_number = user["sub"]

    consumer = ConsumerRepository(db).get_by_service_number(service_number) if service_number else None
    substation_id = consumer.substation_id if consumer else None
    feeder_id = consumer.baseline_feeder_id if consumer else None
    transformer_id = consumer.transformer_id if consumer else None
    area = consumer.area if consumer else None
    lat = payload.latitude if payload.latitude is not None else (consumer.latitude if consumer else 15.8281)
    lng = payload.longitude if payload.longitude is not None else (consumer.longitude if consumer else 78.0373)

    complaint_id = f"CMP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    text_lower = payload.complaint_text.lower()
    initial_priority = (
        "HIGH"
        if any(k in text_lower for k in ("spark", "fire", "smoke", "blast", "shock", "hospital", "burn"))
        else "MEDIUM"
    )

    # 1. Immediately persist complaint into PostgreSQL (status = OPEN)
    record = Complaint(
        complaint_id=complaint_id,
        service_number=consumer.service_number if consumer else service_number,
        substation_id=substation_id,
        feeder_id=feeder_id,
        transformer_id=transformer_id,
        area=area,
        landmark=payload.landmark,
        latitude=lat,
        longitude=lng,
        category=payload.category,
        language=payload.language,
        complaint_text=payload.complaint_text,
        priority=initial_priority,
        status="OPEN",
        data_status="LIVE_APP",
    )
    repo = ComplaintRepository(db)
    record = repo.save(record)

    # 2. Fetch specific meter/asset snapshot to feed into Centralized RAG
    asset_notes = (
        f"Meter: {service_number or 'unknown'} | Feeder: {feeder_id or 'unknown'} | "
        f"DT: {transformer_id or 'unknown'} | Substation: {substation_id or 'unknown'} | "
        f"Category: {payload.category}"
    )
    latest_dt_info = ""
    if transformer_id:
        dt_meta = AssetRepository(db).get_asset_by_id(transformer_id)
        if dt_meta:
            latest_dt_info = f" | DT util={dt_meta.get('latest_utilisation_pct')}% ({dt_meta.get('latest_risk_band')})"
    rag_query = (
        f"{payload.complaint_text}. Category: {payload.category}. "
        f"Asset: {transformer_id or feeder_id or 'distribution asset'}."
    )

    # 3. Call Centralized RAG (RETRIEVAL-ONLY — zero LLM generation in RAG!)
    rag_result = await rag_client.retrieve(
        question=rag_query,
        agent="complaint_agent",
        asset_type="transformer" if transformer_id else "feeder",
        asset_id=transformer_id or feeder_id,
        complaint_type=payload.category,
        additional_notes=asset_notes + latest_dt_info,
        top_k=5,
        request_id=request_id,
    )

    # 4. Forward retrieved RAG citations + complaint context to Multi-Agent Coordinator (:8001)
    agent_citations = [
        {
            "source_id": ch.get("chunk_id") or (rag_result.get("citations") or [{}])[i].get("document_id", "RAG"),
            "title": f"{ch.get('source', 'Document')} — {ch.get('section', 'General')} (p.{ch.get('page', '?')})",
            "excerpt": ch.get("content", ""),
            "verification_status": ch.get("verification_status", "synthetic_demo"),
            "relevance_score": ch.get("relevance_score"),
            "draft_status": ch.get("draft_status"),
            "rule_type": ch.get("rule_type"),
        }
        for i, ch in enumerate(rag_result.get("retrieved_chunks") or [])
    ]

    agent_analysis: Dict[str, Any] = {}
    if feeder_id:
        try:
            agent_analysis = await agent_client.ps03_coordinate(
                feeder_id=feeder_id,
                transformer_id=transformer_id,
                area=area,
                horizon_hours=24,
                required_staff_level=3 if initial_priority == "HIGH" else 2,
                external_rag_citations=agent_citations or None,
                request_id=request_id,
            )
        except Exception as exc:
            agent_analysis = {
                "status": "agent_unavailable",
                "warnings": [f"Agent coordinator unavailable ({type(exc).__name__}); complaint remains queued for staff review."],
            }
    else:
        agent_analysis = await agent_client.run_orchestrator(
            {
                "mode": "complaint_triage",
                "query": payload.complaint_text,
                "requested_by": service_number or "consumer",
                "auto_execute_safe_actions": False,
                "notify_main_backend": False,
                "extra_context": {
                    "complaint_id": complaint_id,
                    "rag_citations": agent_citations,
                },
            },
            request_id=request_id,
        )

    # 5. Persist RAG & Agent results cleanly back to PostgreSQL (NEVER auto-dispatch or auto-resolve!)
    record.rag_context_json = {
        "evidence_found": rag_result.get("evidence_found", False),
        "citations": rag_result.get("citations", []),
        "retrieved_chunks": rag_result.get("retrieved_chunks", []),
        "warnings": rag_result.get("warnings", []),
        "service_mode": rag_result.get("service_mode", "live"),
    }
    record.agent_analysis_json = {
        "summary_risk_level": agent_analysis.get("risk_level") or agent_analysis.get("overall_severity"),
        "staff_approval_required": True,
        "auto_actions_taken": 0,
        "conflicts_and_uncertainties": agent_analysis.get("conflicts_and_uncertainties", []),
        "rag_citations_passed": len(agent_citations),
        "status": agent_analysis.get("status", "needs_review"),
    }
    record.status = "UNDER_REVIEW" if rag_result.get("evidence_found") else "OPEN"
    record = repo.save(record)

    OperationsRepository(db).log_audit(
        actor_id=service_number or "anonymous",
        actor_role=(user.get("role") if user else "customer"),
        action="complaint_submitted",
        entity_type="complaint",
        entity_id=complaint_id,
        details={
            "feeder_id": feeder_id,
            "transformer_id": transformer_id,
            "rag_chunks": len(agent_citations),
            "priority": initial_priority,
        },
        request_id=request_id,
    )
    return ComplaintRepository.serialize(record)


@router.get("/{complaint_id}", response_model=Dict[str, Any])
def get_complaint(
    complaint_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = ComplaintRepository(db).get_by_id(complaint_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")
    role = str(user.get("role", "")).lower()
    if role == "customer" and row.service_number != user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Consumers can only view their own complaints.",
        )
    if role == "employee" and row.assigned_employee_id != user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff members can only view complaints assigned to themselves.",
        )
    return ComplaintRepository.serialize(row)


@router.patch("/{complaint_id}/status", response_model=Dict[str, Any])
def update_complaint_status(
    complaint_id: str,
    payload: ComplaintStatusPatch,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    repo = ComplaintRepository(db)
    record = repo.get_by_id(complaint_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")

    if user["role"] == "employee" and record.assigned_employee_id and record.assigned_employee_id != user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff members may only update complaints assigned to themselves.",
        )

    old_status = record.status
    record.status = payload.status.strip().upper()
    if payload.priority:
        record.priority = payload.priority.strip().upper()
    if user["role"] == "administrator" and payload.assigned_employee_id is not None:
        record.assigned_employee_id = payload.assigned_employee_id or None
    elif user["role"] == "employee" and not record.assigned_employee_id:
        record.assigned_employee_id = user["sub"]
    if record.status == "RESOLVED":
        record.resolved_at_ist = datetime.now(timezone.utc)
    else:
        record.resolved_at_ist = None
    record = repo.save(record)

    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="complaint_status_updated",
        entity_type="complaint",
        entity_id=complaint_id,
        details={"old_status": old_status, "new_status": record.status, "note": payload.note},
        request_id=request_id,
    )
    return ComplaintRepository.serialize(record)


@router.post("/cluster", response_model=Dict[str, Any])
async def cluster_complaints(
    feeder_id: Optional[str] = Query(default=None),
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.cluster_complaints(feeder_id=feeder_id, request_id=request_id)
