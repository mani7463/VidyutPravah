"""SQLAlchemy ORM models for the isolated RAG vector database."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.database.connection import RAGBase

_settings = get_settings()
_SCHEMA = _settings.rag_db_schema
_EMBEDDING_DIM = _settings.embedding_dimension


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentRecord(RAGBase):
    """Metadata registry for ingested knowledge documents."""

    __tablename__ = "documents"
    __table_args__ = (
        Index(f"ix_{_SCHEMA}_documents_category_active", "category", "is_active"),
        {"schema": _SCHEMA},
    )

    document_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    relative_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    effective_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="synthetic_demo", index=True
    )
    draft_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unspecified", index=True
    )
    asset_types: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    extra_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    chunks: Mapped[List["DocumentChunkRecord"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunkRecord(RAGBase):
    """Chunked document text, citation metadata, and pgvector embedding."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        Index(f"ix_{_SCHEMA}_chunks_cat_status", "category", "verification_status"),
        Index(f"ix_{_SCHEMA}_chunks_doc_page", "document_id", "page_number"),
        {"schema": _SCHEMA},
    )

    chunk_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(f"{_SCHEMA}.documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    section: Mapped[str] = mapped_column(String(255), nullable=False, default="General")
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    effective_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="synthetic_demo", index=True
    )
    draft_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unspecified", index=True
    )
    rule_type: Mapped[str] = mapped_column(
        String(48), nullable=False, default="unspecified", index=True
    )
    asset_types: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    embedding: Mapped[List[float]] = mapped_column(Vector(_EMBEDDING_DIM), nullable=False)
    extra_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    document: Mapped[DocumentRecord] = relationship(back_populates="chunks")
