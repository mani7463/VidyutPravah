"""Citation, chunk, and document metadata schemas."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class Citation(BaseModel):
    """Traceable citation pointing to an ingested knowledge document chunk."""

    document_id: str
    document_name: str
    category: str
    page_number: Optional[int] = None
    section: str
    version: str = "1.0"
    effective_date: Optional[str] = None
    verification_status: str = "synthetic_demo"
    draft_status: str = "unspecified"
    rule_type: str = "unspecified"
    relevance_score: float


class RetrievedChunkPayload(BaseModel):
    """Chunk representation returned by retrieval and query endpoints."""

    chunk_id: str
    content: str
    source: str
    category: str
    page: Optional[int] = None
    section: str
    version: str = "1.0"
    effective_date: Optional[str] = None
    verification_status: str = "synthetic_demo"
    draft_status: str = "unspecified"
    rule_type: str = "unspecified"
    relevance_score: float


class DocumentInfo(BaseModel):
    """Metadata view for an ingested knowledge document."""

    document_id: str
    document_name: str
    relative_path: str
    category: str
    file_type: str
    version: str
    effective_date: Optional[str] = None
    verification_status: str
    draft_status: str = "unspecified"
    asset_types: List[str] = Field(default_factory=list)
    page_count: int = 0
    chunk_count: int = 0
    is_active: bool = True
    ingested_at: Optional[str] = None


class DocumentListResponse(BaseModel):
    """Response payload for GET /api/rag/documents."""

    storage_backend: str
    total_documents: int
    total_chunks: int
    documents: List[DocumentInfo] = Field(default_factory=list)
