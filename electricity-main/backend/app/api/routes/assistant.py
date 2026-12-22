from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.clients.agent_client import AgentClient
from app.clients.rag_client import RagClient
from app.database.repositories import OperationsRepository
from app.dependencies import (
    get_agent_client,
    get_db,
    get_rag_client,
    get_request_id,
    require_roles,
)
from app.utils.rag_presenter import present_rag_response

router = APIRouter(prefix="/assistant", tags=["Assistant & Agents"])


class CoordinateRequest(BaseModel):
    feeder_id: str = "KUR-F01"
    transformer_id: Optional[str] = None
    area: Optional[str] = None
    question: Optional[str] = None
    horizon_hours: int = Field(default=24, ge=1, le=720)
    holiday_event_flag: bool = False
    required_staff_level: int = Field(default=2, ge=1, le=3)
    auto_dispatch: bool = False


class ApprovalDecisionReq(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    notes: str = ""


class LocalApprovalReq(BaseModel):
    target_type: str = "complaint"
    target_id: str
    requested_action: str
    decision: str = Field(default="needs_review", pattern="^(approved|rejected|needs_review)$")
    rationale: Optional[str] = None


BLOCKED_AUTO_ACTIONS = {
    "auto_dispatch",
    "switch_equipment",
    "remote_operate",
    "load_transfer",
    "send_public_message",
    "alter_consumer_account",
}


@router.get("/status", response_model=Dict[str, Any])
async def get_assistant_status(
    agent_client: AgentClient = Depends(get_agent_client),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    return {
        "agent_service": await agent_client.health(),
        "rag_service": await rag_client.health(),
    }


class KnowledgeQuestionReq(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    category: Optional[str] = None
    asset_type: Optional[str] = None
    asset_id: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=12)


@router.post("/ask-knowledge", response_model=Dict[str, Any])
async def ask_knowledge(
    payload: KnowledgeQuestionReq,
    request_id: str = Depends(get_request_id),
    _user: Dict[str, Any] = Depends(require_roles("customer", "employee", "administrator")),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Presentation-safe natural-language Q&A backed strictly by retrieved knowledge documents."""
    raw = await rag_client.query_answer(
        question=payload.question,
        agent="coordinator_agent",
        category=payload.category,
        asset_type=payload.asset_type,
        asset_id=payload.asset_id,
        top_k=payload.top_k,
        request_id=request_id,
    )
    return present_rag_response(raw)


@router.post("/coordinate", response_model=Dict[str, Any])
async def coordinate_ps03(
    payload: CoordinateRequest,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    """Query centralized RAG (retrieval-only, NO LLM) then pass citations to PS-03 Coordinator."""
    if payload.auto_dispatch:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Automatic crew dispatch is blocked by policy (TEST-21 / POL07).",
        )

    rag_query = payload.question or (
        f"operating limits overload escalation maintenance guidance for {payload.transformer_id or payload.feeder_id}"
    )
    rag_res = await rag_client.retrieve(
        question=rag_query,
        agent="coordinator_agent",
        asset_type="transformer" if payload.transformer_id else "feeder",
        asset_id=payload.transformer_id or payload.feeder_id,
        top_k=5,
        request_id=request_id,
    )
    citations = [
        {
            "source_id": ch.get("chunk_id") or "RAG",
            "title": f"{ch.get('source', 'Document')} — {ch.get('section', 'General')} (p.{ch.get('page', '?')})",
            "excerpt": ch.get("content", ""),
            "verification_status": ch.get("verification_status", "synthetic_demo"),
            "relevance_score": ch.get("relevance_score"),
            "draft_status": ch.get("draft_status"),
            "rule_type": ch.get("rule_type"),
        }
        for ch in (rag_res.get("retrieved_chunks") or [])
    ]

    result = await agent_client.ps03_coordinate(
        feeder_id=payload.feeder_id,
        transformer_id=payload.transformer_id,
        area=payload.area,
        horizon_hours=payload.horizon_hours,
        holiday_event_flag=payload.holiday_event_flag,
        required_staff_level=payload.required_staff_level,
        external_rag_citations=citations or None,
        request_id=request_id,
    )
    result["rag_evidence_found"] = rag_res.get("evidence_found", False)
    result["rag_warnings"] = rag_res.get("warnings", [])
    result["rag_citations"] = rag_res.get("citations", [])
    return result


@router.post("/meter-health", response_model=Dict[str, Any])
async def meter_health(
    payload: Optional[Dict[str, Any]] = None,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.meter_health(payload or {}, request_id=request_id)


@router.post("/f12", response_model=Dict[str, Any])
async def analyze_f12(
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.analyze_f12(request_id=request_id)


@router.get("/evaluations", response_model=Dict[str, Any])
async def run_evaluations(
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.run_evaluations()


@router.get("/models", response_model=Dict[str, Any])
async def get_models_status(
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    return await agent_client.correct_models()


@router.get("/runs", response_model=List[Dict[str, Any]])
async def list_runs(
    limit: int = Query(default=25, ge=1, le=100),
    agent_client: AgentClient = Depends(get_agent_client),
) -> List[Dict[str, Any]]:
    return await agent_client.list_runs(limit=limit)


@router.get("/approvals/pending", response_model=List[Dict[str, Any]])
async def list_pending_approvals(
    agent_client: AgentClient = Depends(get_agent_client),
) -> List[Dict[str, Any]]:
    return await agent_client.list_pending_approvals()


@router.post("/runs/{run_id}/approvals/{approval_id}", response_model=Dict[str, Any])
async def decide_agent_approval(
    run_id: str,
    approval_id: str,
    payload: ApprovalDecisionReq,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    agent_client: AgentClient = Depends(get_agent_client),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    res = await agent_client.decide_approval(
        run_id=run_id,
        approval_id=approval_id,
        decision=payload.decision,
        decided_by=user["sub"],
        notes=payload.notes,
        request_id=request_id,
    )
    OperationsRepository(db).log_audit(
        actor_id=user["sub"],
        actor_role=user["role"],
        action=f"agent_approval_{payload.decision}",
        entity_type="approval",
        entity_id=approval_id,
        details={"run_id": run_id, "notes": payload.notes},
        request_id=request_id,
    )
    return res


@router.post("/approvals", response_model=Dict[str, Any])
def record_local_approval(
    payload: LocalApprovalReq,
    request_id: str = Depends(get_request_id),
    user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    import uuid

    approval_id = f"APR-{uuid.uuid4().hex[:8].upper()}"
    blocked = payload.requested_action.strip().lower() in BLOCKED_AUTO_ACTIONS
    decision = "rejected" if blocked else payload.decision
    OperationsRepository(db).record_approval(
        approval_id=approval_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        requested_action=payload.requested_action,
        decision=decision,
        reviewer_id=user["sub"],
        reviewer_role=user["role"],
        rationale=payload.rationale,
    )
    return {
        "approval_id": approval_id,
        "decision": decision,
        "requires_review": blocked or decision != "approved",
        "message": (
            f"Action '{payload.requested_action}' is blocked by policy (POL07)."
            if blocked
            else f"Approval '{decision}' recorded."
        ),
    }
