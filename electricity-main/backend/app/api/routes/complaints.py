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
from app.utils.inspection_guidance import (
    build_complaint_rag_query,
    build_inspection_guidance,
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


class FieldObservationRequest(BaseModel):
    observation: str = Field(..., min_length=3, max_length=1500)


async def _retrieve_and_build_guidance(
    *,
    record: Complaint,
    db: Session,
    rag_client: RagClient,
    request_id: str,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Query Centralized RAG once and build structured, sanitized field inspection guidance."""
    latest_dt_info = ""
    if record.transformer_id:
        dt_meta = AssetRepository(db).get_asset_by_id(record.transformer_id)
        if dt_meta and dt_meta.get("latest_utilisation_pct") is not None:
            latest_dt_info = (
                f"Transformer utilisation {dt_meta.get('latest_utilisation_pct')}% "
                f"({dt_meta.get('latest_risk_band') or 'UNKNOWN'})"
            )

    rag_query, query_summary = build_complaint_rag_query(
        complaint_text=record.complaint_text,
        category=record.category,
        language=record.language,
        feeder_id=record.feeder_id,
        transformer_id=record.transformer_id,
        substation_id=record.substation_id,
        area=record.area,
        landmark=record.landmark,
        dt_snapshot=latest_dt_info or None,
    )

    # Single call retrieves passages + LLM answer (or grounded_summary fallback when key absent)
    raw_rag = await rag_client.query_answer(
        question=rag_query,
        agent="complaint_agent",
        asset_type="transformer" if record.transformer_id else "feeder",
        asset_id=record.transformer_id or record.feeder_id,
        top_k=6,
        request_id=request_id,
    )

    guidance = build_inspection_guidance(
        complaint_id=record.complaint_id,
        raw_rag=raw_rag,
        query_summary=query_summary,
        category=record.category,
    )
    return raw_rag, guidance


def _authorize_complaint_staff_or_admin(record: Complaint, user: Dict[str, Any]) -> None:
    role = str(user.get("role", "")).lower()
    if role == "administrator":
        return
    if role == "employee" and record.assigned_employee_id == user["sub"]:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not authorized to access guidelines for this complaint.",
    )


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

    # 2 & 3. Build complaint-specific RAG query & retrieve structured inspection guidance
    # (never blocks complaint persistence if RAG fails or times out!)
    rag_result, inspection_guidance = await _retrieve_and_build_guidance(
        record=record,
        db=db,
        rag_client=rag_client,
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

    # 5. Persist RAG & structured inspection guidance cleanly back to PostgreSQL (NEVER auto-dispatch or auto-resolve!)
    record.rag_context_json = {
        "evidence_found": rag_result.get("evidence_found", False),
        "citations": rag_result.get("citations", []),
        "retrieved_chunks": rag_result.get("retrieved_chunks", []),
        "warnings": rag_result.get("warnings", []),
        "service_mode": rag_result.get("service_mode", "live"),
        "inspection_guidance": inspection_guidance,
    }
    record.agent_analysis_json = {
        "summary_risk_level": agent_analysis.get("risk_level") or agent_analysis.get("overall_severity"),
        "staff_approval_required": True,
        "auto_actions_taken": 0,
        "conflicts_and_uncertainties": agent_analysis.get("conflicts_and_uncertainties", []),
        "rag_citations_passed": len(agent_citations),
        "status": agent_analysis.get("status", "needs_review"),
        "field_observations": [],
    }
    record.status = "UNDER_REVIEW" if inspection_guidance.get("evidence_available") else "OPEN"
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
    if payload.note and payload.note.strip():
        analysis = dict(record.agent_analysis_json or {})
        obs_list = list(analysis.get("field_observations") or [])
        obs_list.append(
            {
                "recorded_by": user["sub"],
                "role": user["role"],
                "note": payload.note.strip()[:1500],
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
                "unverified_observation": True,
                "restoration_confirmed": False,
            }
        )
        analysis["field_observations"] = obs_list
        record.agent_analysis_json = analysis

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


@router.get("/{complaint_id}/guidelines", response_model=Dict[str, Any])
async def get_complaint_guidelines(
    complaint_id: str,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Return structured, sanitized RAG field inspection guidance for an authorized assignee or Admin."""
    repo = ComplaintRepository(db)
    record = repo.get_by_id(complaint_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")
    _authorize_complaint_staff_or_admin(record, user)

    rag_ctx = dict(record.rag_context_json or {})
    guidance = rag_ctx.get("inspection_guidance")
    if not isinstance(guidance, dict) or "inspection_priorities" not in guidance:
        raw_rag, guidance = await _retrieve_and_build_guidance(
            record=record,
            db=db,
            rag_client=rag_client,
            request_id=request_id,
        )
        rag_ctx.update(
            {
                "evidence_found": raw_rag.get("evidence_found", False),
                "citations": raw_rag.get("citations", []),
                "retrieved_chunks": raw_rag.get("retrieved_chunks", []),
                "warnings": raw_rag.get("warnings", []),
                "service_mode": raw_rag.get("service_mode", "live"),
                "inspection_guidance": guidance,
            }
        )
        record.rag_context_json = rag_ctx
        repo.save(record)

    analysis = dict(record.agent_analysis_json or {})
    return {
        **guidance,
        "complaint_status": record.status,
        "priority": record.priority,
        "assigned_employee_id": record.assigned_employee_id,
        "field_observations": list(analysis.get("field_observations") or []),
    }


@router.post("/{complaint_id}/guidelines/refresh", response_model=Dict[str, Any])
async def refresh_complaint_guidelines(
    complaint_id: str,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Re-query Centralized RAG for updated guidelines and persist against the complaint."""
    repo = ComplaintRepository(db)
    record = repo.get_by_id(complaint_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")
    _authorize_complaint_staff_or_admin(record, user)

    raw_rag, guidance = await _retrieve_and_build_guidance(
        record=record,
        db=db,
        rag_client=rag_client,
        request_id=request_id,
    )
    rag_ctx = dict(record.rag_context_json or {})
    rag_ctx.update(
        {
            "evidence_found": raw_rag.get("evidence_found", False),
            "citations": raw_rag.get("citations", []),
            "retrieved_chunks": raw_rag.get("retrieved_chunks", []),
            "warnings": raw_rag.get("warnings", []),
            "service_mode": raw_rag.get("service_mode", "live"),
            "inspection_guidance": guidance,
        }
    )
    record.rag_context_json = rag_ctx
    repo.save(record)

    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="complaint_guidelines_refreshed",
        entity_type="complaint",
        entity_id=complaint_id,
        details={
            "answer_mode": guidance.get("answer_mode"),
            "evidence_available": guidance.get("evidence_available"),
            "source_count": len(guidance.get("sources") or []),
        },
        request_id=request_id,
    )
    analysis = dict(record.agent_analysis_json or {})
    return {
        **guidance,
        "complaint_status": record.status,
        "priority": record.priority,
        "assigned_employee_id": record.assigned_employee_id,
        "field_observations": list(analysis.get("field_observations") or []),
    }


@router.post("/{complaint_id}/observations", response_model=Dict[str, Any])
def add_field_observation(
    complaint_id: str,
    payload: FieldObservationRequest,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Record an unverified field observation without automatically confirming restoration."""
    repo = ComplaintRepository(db)
    record = repo.get_by_id(complaint_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")
    _authorize_complaint_staff_or_admin(record, user)

    analysis = dict(record.agent_analysis_json or {})
    obs_list = list(analysis.get("field_observations") or [])
    entry = {
        "recorded_by": user["sub"],
        "role": user["role"],
        "note": payload.observation.strip(),
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "unverified_observation": True,
        "restoration_confirmed": False,
    }
    obs_list.append(entry)
    analysis["field_observations"] = obs_list
    record.agent_analysis_json = analysis
    repo.save(record)

    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="field_observation_recorded",
        entity_type="complaint",
        entity_id=complaint_id,
        details={"unverified_observation": True, "restoration_confirmed": False},
        request_id=request_id,
    )
    return {
        "complaint_id": complaint_id,
        "observation": entry,
        "field_observations": obs_list,
        "restoration_confirmed": False,
    }


@router.post("/cluster", response_model=Dict[str, Any])
async def cluster_complaints(
    feeder_id: Optional[str] = Query(default=None),
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.cluster_complaints(feeder_id=feeder_id, request_id=request_id)
