"""Vector storage, CRUD, and similarity search backed by PostgreSQL + pgvector."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from sqlalchemy import Engine, delete, select

from app.config import get_settings
from app.database.connection import get_db_session
from app.database.models import DocumentChunkRecord, DocumentRecord
from app.guards.document_approval import OUTDATED_STATUSES, is_document_retrievable
from app.schemas import DocumentChunkData, DocumentInfo, LoadedDocument, SearchResult

logger = logging.getLogger(__name__)


def _matches_asset_filter(
    chunk_asset_types: Optional[Sequence[str]],
    requested_asset_type: Optional[str],
) -> bool:
    if not requested_asset_type:
        return True
    if not chunk_asset_types:
        return True
    return requested_asset_type.strip().lower() in {a.strip().lower() for a in chunk_asset_types}


def get_existing_document_hashes(engine: Optional[Engine] = None) -> Dict[str, str]:
    with get_db_session(engine=engine) as session:
        rows = session.execute(select(DocumentRecord.document_id, DocumentRecord.file_hash)).all()
        return {row[0]: row[1] for row in rows}


def list_stored_documents(engine: Optional[Engine] = None) -> List[DocumentInfo]:
    with get_db_session(engine=engine) as session:
        records = session.execute(select(DocumentRecord).order_by(DocumentRecord.relative_path.asc())).scalars().all()
        return [
            DocumentInfo(
                document_id=rec.document_id,
                document_name=rec.document_name,
                relative_path=rec.relative_path,
                category=rec.category,
                file_type=rec.file_type,
                version=rec.version,
                effective_date=rec.effective_date,
                verification_status=rec.verification_status,
                draft_status=rec.draft_status,
                asset_types=list(rec.asset_types or []),
                page_count=rec.page_count,
                chunk_count=rec.chunk_count,
                is_active=rec.is_active,
                ingested_at=rec.ingested_at.isoformat() if rec.ingested_at else None,
            )
            for rec in records
        ]


def delete_stored_document(document_id: str, engine: Optional[Engine] = None) -> Tuple[bool, Optional[str]]:
    with get_db_session(engine=engine) as session:
        rec = session.get(DocumentRecord, document_id)
        if rec is None:
            return False, None
        rel_path = rec.relative_path
        session.execute(delete(DocumentChunkRecord).where(DocumentChunkRecord.document_id == document_id))
        session.delete(rec)
        return True, rel_path


def store_vectors(
    document: LoadedDocument,
    chunks: Sequence[DocumentChunkData],
    page_count: int = 0,
    engine: Optional[Engine] = None,
    force_reingest: bool = False,
) -> Tuple[bool, int]:
    """Safely upsert a document and replace its chunks/embeddings in PostgreSQL + pgvector."""
    settings = get_settings()
    for chunk in chunks:
        if chunk.embedding is None:
            raise ValueError(f"Chunk '{chunk.chunk_id}' is missing an embedding vector")
        if len(chunk.embedding) != settings.embedding_dimension:
            raise ValueError(
                f"Chunk '{chunk.chunk_id}' embedding length {len(chunk.embedding)} "
                f"does not match EMBEDDING_DIMENSION={settings.embedding_dimension}"
            )

    with get_db_session(engine=engine) as session:
        existing = session.get(DocumentRecord, document.document_id)
        if existing is not None and not force_reingest and existing.file_hash == document.file_hash:
            return False, existing.chunk_count

        dup_doc = session.execute(
            select(DocumentRecord).where(
                DocumentRecord.file_hash == document.file_hash,
                DocumentRecord.document_id != document.document_id,
            )
        ).scalar_one_or_none()
        if dup_doc is not None and not force_reingest:
            return False, 0

        now = datetime.now(timezone.utc)
        if existing is None:
            session.add(
                DocumentRecord(
                    document_id=document.document_id,
                    document_name=document.document_name,
                    relative_path=document.relative_path,
                    file_hash=document.file_hash,
                    category=document.category,
                    file_type=document.file_type,
                    version=document.version,
                    effective_date=document.effective_date,
                    verification_status=document.verification_status,
                    draft_status=document.draft_status,
                    asset_types=list(document.asset_types),
                    page_count=page_count,
                    chunk_count=len(chunks),
                    is_active=document.is_active,
                    extra_metadata=dict(document.extra_metadata),
                    ingested_at=now,
                    updated_at=now,
                )
            )
            session.flush()
        else:
            existing.document_name = document.document_name
            existing.relative_path = document.relative_path
            existing.file_hash = document.file_hash
            existing.category = document.category
            existing.file_type = document.file_type
            existing.version = document.version
            existing.effective_date = document.effective_date
            existing.verification_status = document.verification_status
            existing.draft_status = document.draft_status
            existing.asset_types = list(document.asset_types)
            existing.page_count = page_count
            existing.chunk_count = len(chunks)
            existing.is_active = document.is_active
            existing.extra_metadata = dict(document.extra_metadata)
            existing.updated_at = now
            session.execute(delete(DocumentChunkRecord).where(DocumentChunkRecord.document_id == document.document_id))
            session.flush()

        for chunk in chunks:
            session.add(
                DocumentChunkRecord(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    document_name=chunk.document_name,
                    category=chunk.category,
                    section=chunk.section,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    token_estimate=chunk.token_estimate,
                    version=chunk.version,
                    effective_date=chunk.effective_date,
                    verification_status=chunk.verification_status,
                    draft_status=chunk.draft_status,
                    rule_type=chunk.rule_type,
                    asset_types=list(chunk.asset_types),
                    embedding=chunk.embedding,
                    extra_metadata=dict(chunk.extra_metadata),
                    created_at=now,
                )
            )

    return True, len(chunks)


def similarity_search(
    query_embedding: List[float],
    top_k: int = 5,
    categories: Optional[Sequence[str]] = None,
    asset_type: Optional[str] = None,
    rule_type: Optional[str] = None,
    include_outdated: bool = False,
    min_similarity: Optional[float] = None,
    engine: Optional[Engine] = None,
) -> List[SearchResult]:
    """Perform pgvector cosine similarity search with approval and metadata filters."""
    settings = get_settings()
    threshold = settings.rag_similarity_threshold if min_similarity is None else min_similarity
    fetch_limit = max(top_k * settings.rag_candidate_multiplier, 15)

    with get_db_session(engine=engine) as session:
        dialect = session.bind.dialect.name if session.bind else "postgresql"

        if dialect == "postgresql":
            distance_expr = DocumentChunkRecord.embedding.cosine_distance(query_embedding)
            stmt = select(DocumentChunkRecord, distance_expr.label("distance")).join(
                DocumentRecord, DocumentChunkRecord.document_id == DocumentRecord.document_id
            )
            if categories:
                stmt = stmt.where(DocumentChunkRecord.category.in_([c.strip().lower() for c in categories]))
            if rule_type:
                stmt = stmt.where(DocumentChunkRecord.rule_type == rule_type.strip().lower())
            if not include_outdated:
                stmt = stmt.where(DocumentRecord.is_active.is_(True))
                stmt = stmt.where(DocumentChunkRecord.verification_status.notin_(sorted(OUTDATED_STATUSES)))
            stmt = stmt.order_by(distance_expr.asc()).limit(fetch_limit)
            scored_rows = [
                (rec, max(0.0, min(1.0, 1.0 - float(dist))))
                for rec, dist in session.execute(stmt).all()
            ]
        else:
            stmt = select(DocumentChunkRecord)
            if categories:
                stmt = stmt.where(DocumentChunkRecord.category.in_([c.strip().lower() for c in categories]))
            q = np.asarray(query_embedding, dtype=np.float32)
            q_norm = np.linalg.norm(q) or 1.0
            scored_rows = []
            for rec in session.execute(stmt).scalars().all():
                v = np.asarray(rec.embedding, dtype=np.float32)
                sim = float(np.dot(q, v) / (q_norm * (np.linalg.norm(v) or 1.0)))
                scored_rows.append((rec, max(0.0, min(1.0, sim))))
            scored_rows.sort(key=lambda item: item[1], reverse=True)

        results: List[SearchResult] = []
        for rec, sim in scored_rows:
            if not is_document_retrievable(rec.verification_status, rec.extra_metadata, include_outdated=include_outdated):
                continue
            if not _matches_asset_filter(rec.asset_types, asset_type):
                continue
            if rule_type and rec.rule_type.lower() != rule_type.strip().lower():
                continue
            if sim < threshold:
                continue
            results.append(
                SearchResult(
                    chunk_id=rec.chunk_id,
                    document_id=rec.document_id,
                    document_name=rec.document_name,
                    category=rec.category,
                    section=rec.section,
                    page_number=rec.page_number,
                    content=rec.content,
                    version=rec.version,
                    effective_date=rec.effective_date,
                    verification_status=rec.verification_status,
                    asset_types=list(rec.asset_types or []),
                    similarity_score=round(sim, 4),
                    relevance_score=round(sim, 4),
                    draft_status=rec.draft_status,
                    rule_type=rec.rule_type,
                    extra_metadata=dict(rec.extra_metadata or {}),
                )
            )
            if len(results) >= fetch_limit:
                break
        return results


class InMemoryVectorStore:
    """In-memory cosine-similarity store for unit tests and opt-in local Swagger dev mode."""

    def __init__(self) -> None:
        self.documents: Dict[str, LoadedDocument] = {}
        self.page_counts: Dict[str, int] = {}
        self.ingested_at: Dict[str, str] = {}
        self.chunks: List[DocumentChunkData] = []

    def upsert(
        self,
        document: LoadedDocument,
        chunks: Sequence[DocumentChunkData],
        page_count: int = 0,
        force_reingest: bool = False,
    ) -> Tuple[bool, int]:
        existing = self.documents.get(document.document_id)
        if existing and not force_reingest and existing.file_hash == document.file_hash:
            return False, sum(1 for c in self.chunks if c.document_id == document.document_id)
        for doc_id, other in self.documents.items():
            if doc_id != document.document_id and other.file_hash == document.file_hash and not force_reingest:
                return False, 0

        self.documents[document.document_id] = document
        self.page_counts[document.document_id] = page_count or len({c.page_number for c in chunks if c.page_number is not None})
        self.ingested_at[document.document_id] = datetime.now(timezone.utc).isoformat()
        self.chunks = [c for c in self.chunks if c.document_id != document.document_id]
        self.chunks.extend(chunks)
        return True, len(chunks)

    def list_documents(self) -> List[DocumentInfo]:
        return [
            DocumentInfo(
                document_id=doc.document_id,
                document_name=doc.document_name,
                relative_path=doc.relative_path,
                category=doc.category,
                file_type=doc.file_type,
                version=doc.version,
                effective_date=doc.effective_date,
                verification_status=doc.verification_status,
                draft_status=doc.draft_status,
                asset_types=list(doc.asset_types),
                page_count=self.page_counts.get(doc_id, 0),
                chunk_count=sum(1 for c in self.chunks if c.document_id == doc_id),
                is_active=doc.is_active,
                ingested_at=self.ingested_at.get(doc_id),
            )
            for doc_id, doc in sorted(self.documents.items(), key=lambda kv: kv[1].relative_path)
        ]

    def get_document(self, document_id: str) -> Optional[LoadedDocument]:
        return self.documents.get(document_id)

    def delete_document(self, document_id: str) -> bool:
        if document_id not in self.documents:
            return False
        del self.documents[document_id]
        self.page_counts.pop(document_id, None)
        self.ingested_at.pop(document_id, None)
        self.chunks = [c for c in self.chunks if c.document_id != document_id]
        return True

    def search(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        categories: Optional[Sequence[str]] = None,
        asset_type: Optional[str] = None,
        rule_type: Optional[str] = None,
        include_outdated: bool = False,
        min_similarity: Optional[float] = None,
    ) -> List[SearchResult]:
        settings = get_settings()
        threshold = settings.rag_similarity_threshold if min_similarity is None else min_similarity
        norm_cats = {c.strip().lower() for c in categories} if categories else None
        q = np.asarray(query_embedding, dtype=np.float32)
        q_norm = np.linalg.norm(q) or 1.0

        candidates: List[SearchResult] = []
        for chunk in self.chunks:
            if chunk.embedding is None:
                continue
            doc = self.documents.get(chunk.document_id)
            if not include_outdated and doc and not doc.is_active:
                continue
            if not is_document_retrievable(chunk.verification_status, chunk.extra_metadata, include_outdated=include_outdated):
                continue
            if norm_cats and chunk.category.lower() not in norm_cats:
                continue
            if not _matches_asset_filter(chunk.asset_types, asset_type):
                continue
            if rule_type and chunk.rule_type.lower() != rule_type.strip().lower():
                continue

            v = np.asarray(chunk.embedding, dtype=np.float32)
            sim = max(0.0, min(1.0, float(np.dot(q, v) / (q_norm * (np.linalg.norm(v) or 1.0)))))
            if sim < threshold:
                continue
            candidates.append(
                SearchResult(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    document_name=chunk.document_name,
                    category=chunk.category,
                    section=chunk.section,
                    page_number=chunk.page_number,
                    content=chunk.content,
                    version=chunk.version,
                    effective_date=chunk.effective_date,
                    verification_status=chunk.verification_status,
                    asset_types=list(chunk.asset_types),
                    similarity_score=round(sim, 4),
                    relevance_score=round(sim, 4),
                    draft_status=chunk.draft_status,
                    rule_type=chunk.rule_type,
                    extra_metadata=dict(chunk.extra_metadata),
                )
            )

        candidates.sort(key=lambda r: r.similarity_score, reverse=True)
        return candidates[: max(top_k * settings.rag_candidate_multiplier, 15)]
