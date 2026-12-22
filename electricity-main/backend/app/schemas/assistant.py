from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    kind: str = "record"
    id: str
    source: str
    observed_at: Optional[str] = None
    last_verified_at: Optional[str] = None
    verification_status: Optional[str] = None


class CitationItem(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    source_uri: Optional[str] = None
    version: Optional[str] = None
    page_or_section: Optional[str] = None
    excerpt: str
    score: Optional[float] = None
    approval_status: str = "approved"


# Main -> Agent contract (Master Technical Specification p.20)
class AgentRunRequest(BaseModel):
    request_id: str
    task: str = Field(
        ...,
        description="forecast_risk | complaint_analysis | outage_analysis | asset_health | field_coordination | assistant_qa",
    )
    query: str
    asset_id: Optional[str] = None
    locale: str = "en"
    as_of: Optional[str] = None
    context: Dict[str, Any] = Field(default_factory=dict)


class AgentRunResponse(BaseModel):
    request_id: str
    status: str = "needs_review"
    verified_facts: List[Dict[str, Any]] = Field(default_factory=list)
    predictions: List[Dict[str, Any]] = Field(default_factory=list)
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    evidence: List[EvidenceItem] = Field(default_factory=list)
    citations: List[CitationItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    requires_review: bool = True


# Main/Agent -> RAG contract (Master Technical Specification p.20)
class RagRetrieveRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    locale: str = "en"
    top_k: int = Field(default=5, ge=1, le=20)
    approved_only: bool = True
    document_type: Optional[str] = None
    asset_scope: Optional[str] = None


class RagRetrieveResponse(BaseModel):
    passages: List[CitationItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    evidence_found: bool = False
    service_mode: str = "mock"


# Public Main API assistant schemas
class AssistantAskRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    task: str = Field(default="assistant_qa")
    asset_id: Optional[str] = None
    locale: str = Field(default="en", pattern="^(en|te|te-Latn)$")
    as_of: Optional[str] = None
    auto_dispatch: bool = Field(
        default=False,
        description="Must remain false; automatic dispatch is blocked by policy (TEST-21).",
    )


class AssistantAskResponse(BaseModel):
    request_id: str
    status: str
    verified_facts: List[Dict[str, Any]] = Field(default_factory=list)
    predictions: List[Dict[str, Any]] = Field(default_factory=list)
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    evidence: List[EvidenceItem] = Field(default_factory=list)
    citations: List[CitationItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    requires_review: bool = True
    service_mode: str = "mock"


class ApprovalActionRequest(BaseModel):
    target_type: str = Field(..., min_length=1, max_length=64)
    target_id: str = Field(..., min_length=1, max_length=64)
    requested_action: str = Field(..., min_length=1, max_length=128)
    decision: str = Field(..., pattern="^(approved|rejected|needs_review)$")
    reviewer_id: str = Field(..., min_length=1, max_length=64)
    reviewer_role: str = Field(..., pattern="^(employee|engineer|administrator)$")
    evidence_ids: List[str] = Field(default_factory=list)
    rationale: Optional[str] = None
