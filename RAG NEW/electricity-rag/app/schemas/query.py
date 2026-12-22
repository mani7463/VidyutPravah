"""Query, ingestion, upload, delete, health schemas and internal dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.config import ALLOWED_AGENTS, DOCUMENT_CATEGORIES
from app.schemas.citation import Citation, DocumentInfo, RetrievedChunkPayload

AgentName = Literal["demand_risk_agent", "complaint_agent", "coordinator_agent"]
ResponseMode = Literal["answer", "retrieve"]


class RAGQueryContext(BaseModel):
    """Optional operational context sent by the calling AI agent."""

    asset_type: Optional[str] = Field(default=None, max_length=64)
    asset_id: Optional[str] = Field(default=None, max_length=64)
    complaint_type: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=64)
    rule_type: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Optional filter: 'published_reference', 'proposed_project_rule', or 'mixed_reference_and_proposed'.",
    )
    include_outdated: bool = Field(default=False)
    additional_notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        normalized = value.strip().lower()
        if normalized not in DOCUMENT_CATEGORIES:
            raise ValueError(
                f"Unknown category '{value}'. Allowed: {', '.join(DOCUMENT_CATEGORIES)}"
            )
        return normalized

    @field_validator("rule_type")
    @classmethod
    def validate_rule_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        allowed = {
            "published_reference",
            "proposed_project_rule",
            "mixed_reference_and_proposed",
            "unspecified",
        }
        normalized = value.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"Unknown rule_type '{value}'. Allowed: {', '.join(sorted(allowed))}")
        return normalized

    @field_validator("asset_type", "complaint_type")
    @classmethod
    def normalize_optional_token(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        return cleaned or None


class RAGQueryRequest(BaseModel):
    """Request payload for POST /api/rag/query."""

    question: str = Field(..., min_length=3, max_length=2000)
    agent: AgentName = Field(
        ...,
        description=f"Calling agent name. Allowed: {', '.join(ALLOWED_AGENTS)}",
    )
    context: RAGQueryContext = Field(default_factory=RAGQueryContext)
    category: Optional[str] = Field(default=None)
    top_k: int = Field(default=5, ge=1, le=20)
    response_mode: ResponseMode = Field(default="answer")

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("question must contain at least 3 non-whitespace characters")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_top_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        normalized = value.strip().lower()
        if normalized not in DOCUMENT_CATEGORIES:
            raise ValueError(
                f"Unknown category '{value}'. Allowed: {', '.join(DOCUMENT_CATEGORIES)}"
            )
        return normalized


class RetrieveOnlyRequest(BaseModel):
    """Request payload for POST /api/rag/retrieve."""

    question: str = Field(..., min_length=3, max_length=2000)
    agent: AgentName = Field(default="coordinator_agent")
    context: RAGQueryContext = Field(default_factory=RAGQueryContext)
    category: Optional[str] = Field(default=None)
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("question must contain at least 3 non-whitespace characters")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        normalized = value.strip().lower()
        if normalized not in DOCUMENT_CATEGORIES:
            raise ValueError(
                f"Unknown category '{value}'. Allowed: {', '.join(DOCUMENT_CATEGORIES)}"
            )
        return normalized


class RAGQueryResponse(BaseModel):
    """Response payload for POST /api/rag/query and POST /api/rag/retrieve."""

    status: Literal["success", "insufficient_evidence", "error"]
    question: str
    agent: str
    response_mode: ResponseMode
    answer: Optional[str] = None
    evidence_found: bool
    citations: List[Citation] = Field(default_factory=list)
    retrieved_chunks: List[RetrievedChunkPayload] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class UploadDocumentResponse(BaseModel):
    """Response payload for POST /api/rag/documents/upload."""

    status: Literal["ingested", "skipped_unchanged", "skipped_duplicate"]
    message: str
    document: DocumentInfo
    warnings: List[str] = Field(default_factory=list)


class IngestRequest(BaseModel):
    """Request payload for POST /api/rag/documents/ingest."""

    categories: Optional[List[str]] = Field(default=None)
    force: bool = Field(default=False)

    @field_validator("categories")
    @classmethod
    def validate_categories(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if not value:
            return None
        cleaned = []
        for cat in value:
            norm = cat.strip().lower()
            if norm not in DOCUMENT_CATEGORIES:
                raise ValueError(
                    f"Unknown category '{cat}'. Allowed: {', '.join(DOCUMENT_CATEGORIES)}"
                )
            cleaned.append(norm)
        return cleaned


class IngestResponse(BaseModel):
    """Response payload for POST /api/rag/documents/ingest."""

    storage_backend: str
    discovered: int
    ingested: int
    skipped_unchanged: int
    skipped_duplicates: int
    failed: int
    total_chunks: int
    warnings: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


class DeleteDocumentResponse(BaseModel):
    """Response payload for DELETE /api/rag/documents/{document_id}."""

    status: Literal["deleted"]
    document_id: str
    file_deleted: bool = False


class HealthResponse(BaseModel):
    """Response payload for GET /api/rag/health."""

    status: Literal["ok", "degraded"]
    storage_backend: str
    database_connected: bool
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int
    openai_configured: bool
    similarity_threshold: float
    total_documents: int
    total_chunks: int
    warnings: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Internal pipeline dataclasses
# ---------------------------------------------------------------------------


@dataclass
class LoadedDocument:
    """Represents a raw document discovered under documents/approved/ or documents/demo/."""

    document_id: str
    document_name: str
    file_path: str
    relative_path: str
    category: str
    file_type: str
    file_hash: str
    version: str = "1.0"
    effective_date: Optional[str] = None
    verification_status: str = "synthetic_demo"
    draft_status: str = "unspecified"
    asset_types: List[str] = field(default_factory=list)
    is_active: bool = True
    extra_metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedPage:
    """Extracted text content for a single logical page unit."""

    page_number: Optional[int]
    raw_text: str
    headings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DocumentChunkData:
    """A section-aware chunk ready for embedding and vector storage."""

    chunk_id: str
    document_id: str
    document_name: str
    category: str
    section: str
    page_number: Optional[int]
    chunk_index: int
    content: str
    token_estimate: int
    version: str = "1.0"
    effective_date: Optional[str] = None
    verification_status: str = "synthetic_demo"
    draft_status: str = "unspecified"
    rule_type: str = "unspecified"
    asset_types: List[str] = field(default_factory=list)
    extra_metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: Optional[List[float]] = None


@dataclass
class SearchResult:
    """A scored chunk returned by vector similarity search and/or reranker."""

    chunk_id: str
    document_id: str
    document_name: str
    category: str
    section: str
    page_number: Optional[int]
    content: str
    version: str
    effective_date: Optional[str]
    verification_status: str
    asset_types: List[str]
    similarity_score: float
    relevance_score: float
    extra_metadata: Dict[str, Any] = field(default_factory=dict)
    draft_status: str = "unspecified"
    rule_type: str = "unspecified"
