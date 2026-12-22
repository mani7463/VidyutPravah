"""Administrator portal routes: RAG document ingestion (all 7 categories), staff, ops & audit."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.clients.rag_client import RagClient, UI_CATEGORY_TO_RAG_CATEGORY
from app.database.models import Task
from app.database.repositories import EmployeeRepository, OperationsRepository
from app.dependencies import get_db, get_rag_client, get_request_id, require_roles
from app.utils.rag_presenter import is_internal_doc, present_rag_response

router = APIRouter(prefix="/admin", tags=["Administrator"])


class RagTestQuery(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    category: Optional[str] = None
    agent: str = "coordinator_agent"
    asset_type: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=20)


class TaskCreateReq(BaseModel):
    substation_id: Optional[str] = None
    issue: str = Field(..., min_length=5, max_length=1000)
    assigned_employee_id: Optional[str] = None
    service_number: Optional[str] = None
    asset_id: Optional[str] = None
    priority: str = "MEDIUM"


@router.get("/rag/categories", response_model=List[Dict[str, str]])
def list_rag_categories() -> List[Dict[str, str]]:
    """Canonical UI categories requested for the Admin document-ingestion portal."""
    return [
        {"key": "guidelines", "label": "Guidelines", "rag_category": "operating_limits"},
        {"key": "predictive_measures", "label": "Predictive Measures", "rag_category": "maintenance"},
        {"key": "procedures", "label": "Procedures", "rag_category": "field_verification"},
        {"key": "safety", "label": "Safety", "rag_category": "operating_limits"},
        {"key": "communication", "label": "Communication", "rag_category": "communication"},
        {"key": "feeder_operations", "label": "Feeder Operations", "rag_category": "network_mapping"},
        {"key": "outage_measurements", "label": "Outage Measurements", "rag_category": "fault_outage"},
        {"key": "escalation", "label": "Escalation Rules", "rag_category": "escalation"},
    ]


@router.get("/rag/documents", response_model=Dict[str, Any])
async def list_rag_documents(
    include_internal: bool = Query(default=False),
    _user: Dict[str, Any] = Depends(require_roles("administrator")),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """List ingested documents, excluding internal developer docs unless explicitly requested."""
    try:
        data = await rag_client.list_documents()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge document service is currently unavailable.",
        ) from exc

    if not include_internal:
        docs = [
            d for d in (data.get("documents") or [])
            if d.get("is_active", True) and not is_internal_doc(d.get("document_name", ""))
        ]
        return {
            "total_documents": len(docs),
            "total_chunks": sum(int(d.get("chunk_count") or 0) for d in docs),
            "documents": docs,
        }
    return data


@router.post("/rag/ask", response_model=Dict[str, Any])
async def ask_rag_knowledge(
    payload: RagTestQuery,
    request_id: str = Depends(get_request_id),
    _user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Presentation-safe knowledge Q&A endpoint returning clean Markdown answer + expandable sources."""
    raw = await rag_client.query_answer(
        question=payload.question,
        agent=payload.agent,
        category=payload.category,
        asset_type=payload.asset_type,
        top_k=payload.top_k,
        request_id=request_id,
    )
    return present_rag_response(raw)


@router.post("/rag/documents/upload", response_model=Dict[str, Any])
async def upload_rag_document(
    file: UploadFile = File(...),
    category: str = Form(...),
    tier: str = Form(default="demo"),
    version: str = Form(default="1.0"),
    effective_date: Optional[str] = Form(default=None),
    verification_status: str = Form(default="synthetic_demo"),
    asset_types: Optional[str] = Form(default=None),
    force_reingest: bool = Form(default=False),
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("administrator")),
    rag_client: RagClient = Depends(get_rag_client),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Proxy Admin file upload straight to centralized RAG service (:8002)."""
    if category.lower() not in UI_CATEGORY_TO_RAG_CATEGORY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported category '{category}'. Allowed: {sorted(UI_CATEGORY_TO_RAG_CATEGORY.keys())}",
        )
    content = await file.read()
    try:
        result = await rag_client.upload_document(
            filename=file.filename or "uploaded_document.pdf",
            content=content,
            content_type=file.content_type or "application/octet-stream",
            category=category,
            tier=tier,
            version=version,
            effective_date=effective_date,
            verification_status=verification_status,
            asset_types=asset_types,
            force_reingest=force_reingest,
            request_id=request_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"RAG upload/ingestion failed: {exc}",
        ) from exc

    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="rag_document_ingested",
        entity_type="rag_document",
        entity_id=(result.get("document") or {}).get("document_id"),
        details={
            "filename": file.filename,
            "ui_category": category,
            "rag_category": UI_CATEGORY_TO_RAG_CATEGORY[category.lower()],
            "tier": tier,
            "status": result.get("status"),
        },
        request_id=request_id,
    )
    return result


@router.delete("/rag/documents/{document_id}", response_model=Dict[str, Any])
async def delete_rag_document(
    document_id: str,
    delete_file: bool = Query(default=False),
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("administrator")),
    rag_client: RagClient = Depends(get_rag_client),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        result = await rag_client.delete_document(document_id=document_id, delete_file=delete_file)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"RAG delete failed: {exc}",
        ) from exc

    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="rag_document_deleted",
        entity_type="rag_document",
        entity_id=document_id,
        request_id=request_id,
    )
    return result


@router.post("/rag/retrieve", response_model=Dict[str, Any])
async def test_rag_retrieve(
    payload: RagTestQuery,
    request_id: str = Depends(get_request_id),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Retrieval-only query test (NO LLM generation in RAG)."""
    return await rag_client.retrieve(
        question=payload.question,
        agent=payload.agent,
        category=payload.category,
        asset_type=payload.asset_type,
        top_k=payload.top_k,
        request_id=request_id,
    )


@router.get("/employees", response_model=List[Dict[str, Any]])
def list_employees(
    substation_id: Optional[str] = None,
    available_only: bool = Query(default=False),
    _user: Dict[str, Any] = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Administrator-only complete staff roster with live workload, task, and substation stats."""
    return EmployeeRepository(db).list_employees(substation_id=substation_id, available_only=available_only)


@router.get("/alerts", response_model=List[Dict[str, Any]])
def list_alerts(
    severity: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=400),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OperationsRepository(db).list_alerts(severity=severity, limit=limit)


@router.get("/maintenance", response_model=List[Dict[str, Any]])
def list_maintenance(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OperationsRepository(db).list_maintenance(limit=limit)


@router.get("/tasks", response_model=List[Dict[str, Any]])
def list_tasks(
    _user: Dict[str, Any] = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Administrator-only view of all assigned tasks across staff."""
    return OperationsRepository(db).list_tasks()


@router.post("/tasks", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreateReq,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    task_id = f"TASK-{uuid.uuid4().hex[:8].upper()}"
    rec = Task(
        task_id=task_id,
        substation_id=payload.substation_id,
        issue=payload.issue,
        assigned_employee_id=payload.assigned_employee_id,
        service_number=payload.service_number,
        asset_id=payload.asset_id,
        priority=payload.priority.upper(),
        status="OPEN",
        created_at_ist=datetime.now(timezone.utc),
        approved_by=user["sub"],
    )
    db.add(rec)
    db.commit()
    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action="task_created",
        entity_type="task",
        entity_id=task_id,
        details={"asset_id": payload.asset_id, "assigned_employee_id": payload.assigned_employee_id},
        request_id=request_id,
    )
    return {
        "task_id": task_id,
        "issue": rec.issue,
        "status": rec.status,
        "priority": rec.priority,
        "assigned_employee_id": rec.assigned_employee_id,
        "approved_by": rec.approved_by,
    }


@router.get("/audit-logs", response_model=List[Dict[str, Any]])
def list_audit_logs(
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OperationsRepository(db).list_audit_logs(limit=limit)


@router.get("/demo-scenarios", response_model=List[Dict[str, Any]])
def list_demo_scenarios(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    return OperationsRepository(db).list_demo_scenarios(limit=100)
