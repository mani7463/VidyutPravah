"""Shared RAGService orchestrating ingestion, guards, CRUD, retrieval, and generation."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import List, Optional, Sequence

from sqlalchemy import Engine

from app.config import DOCUMENT_CATEGORIES, DOCUMENT_TIERS, RAGSettings, get_settings
from app.database.connection import check_db_connection, init_vector_db
from app.guards.document_approval import validate_document_for_ingestion
from app.ingestion.chunker import create_chunks
from app.ingestion.document_loader import (
    SUPPORTED_EXTENSIONS,
    build_embedding_input,
    extract_document_text,
    ingest_documents,
    load_single_document,
)
from app.ingestion.embedding_service import EmbeddingService, generate_embeddings
from app.retrieval.generator import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    LLMService,
    build_chunk_payloads,
    build_citations,
    build_context,
    generate_grounded_answer,
)
from app.retrieval.retriever import detect_document_warnings, retrieve_relevant_chunks
from app.retrieval.vector_search import (
    InMemoryVectorStore,
    delete_stored_document,
    list_stored_documents,
    store_vectors,
)
from app.schemas import (
    DeleteDocumentResponse,
    DocumentInfo,
    DocumentListResponse,
    HealthResponse,
    IngestResponse,
    RAGQueryRequest,
    RAGQueryResponse,
    UploadDocumentResponse,
)

logger = logging.getLogger(__name__)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_filename(raw_name: str) -> str:
    base = Path(raw_name).name.strip()
    if not base:
        raise ValueError("Uploaded file must have a valid filename")
    cleaned = _SAFE_FILENAME_RE.sub("_", base)
    return f"doc{cleaned}" if cleaned.startswith(".") else cleaned


class RAGService:
    """High-level facade shared by ingest, query, and health routers."""

    def __init__(
        self,
        settings: Optional[RAGSettings] = None,
        embedding_service: Optional[EmbeddingService] = None,
        llm_service: Optional[LLMService] = None,
        engine: Optional[Engine] = None,
        memory_store: Optional[InMemoryVectorStore] = None,
        preload_memory: bool = True,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedding_service = embedding_service or EmbeddingService(self.settings)
        self.llm_service = llm_service or LLMService(self.settings)
        self.engine = engine

        if memory_store is not None:
            self.memory_store: Optional[InMemoryVectorStore] = memory_store
            self.storage_backend = "memory"
            self._preloaded = True
        elif self.settings.rag_storage_backend == "memory":
            self.memory_store = InMemoryVectorStore()
            self.storage_backend = "memory"
            self._preloaded = not preload_memory
        else:
            self.memory_store = None
            self.storage_backend = "pgvector"
            self._preloaded = True

    def _ensure_memory_preloaded(self) -> None:
        if self.memory_store is not None and not self._preloaded:
            self._preloaded = True
            logger.info("Preloading documents from %s into memory backend...", self.settings.rag_documents_dir)
            ingest_documents(
                documents_dir=self.settings.rag_documents_dir,
                embedding_service=self.embedding_service,
                memory_store=self.memory_store,
                initialize_db=False,
            )

    def _dev_mode_warnings(self) -> List[str]:
        warnings: List[str] = []
        if self.storage_backend == "memory":
            warnings.append("Running in opt-in RAG_STORAGE_BACKEND=memory mode (dev/Swagger testing only).")
        if getattr(self.embedding_service, "provider", "") == "local_tfidf":
            warnings.append("Using opt-in EMBEDDING_PROVIDER=local_tfidf (dev/testing mode).")
        return warnings

    def get_health(self) -> HealthResponse:
        warnings = self._dev_mode_warnings()
        db_connected = False
        total_docs = 0
        total_chunks = 0
        status_label = "ok"

        if self.memory_store is not None:
            self._ensure_memory_preloaded()
            db_connected = True
            docs = self.memory_store.list_documents()
            total_docs, total_chunks = len(docs), sum(d.chunk_count for d in docs)
        else:
            try:
                db_connected = check_db_connection(engine=self.engine)
                if db_connected:
                    docs = list_stored_documents(engine=self.engine)
                    total_docs, total_chunks = len(docs), sum(d.chunk_count for d in docs)
                else:
                    status_label = "degraded"
                    warnings.append("PostgreSQL reachable, but pgvector extension is NOT installed.")
            except Exception as exc:
                status_label = "degraded"
                warnings.append(f"Database connection error: {exc}")

        if not self.settings.openai_api_key:
            warnings.append("OPENAI_API_KEY not set; /retrieve works, response_mode='answer' requires it.")

        return HealthResponse(
            status=status_label,
            storage_backend=self.storage_backend,
            database_connected=db_connected,
            embedding_provider=getattr(self.embedding_service, "provider", "custom"),
            embedding_model=getattr(self.embedding_service, "model_name", "custom"),
            embedding_dimension=self.embedding_service.expected_dimension,
            openai_configured=bool(self.settings.openai_api_key),
            similarity_threshold=self.settings.rag_similarity_threshold,
            total_documents=total_docs,
            total_chunks=total_chunks,
            warnings=warnings,
        )

    def list_documents(self) -> DocumentListResponse:
        if self.memory_store is not None:
            self._ensure_memory_preloaded()
            docs = self.memory_store.list_documents()
        else:
            docs = list_stored_documents(engine=self.engine)
        return DocumentListResponse(
            storage_backend=self.storage_backend,
            total_documents=len(docs),
            total_chunks=sum(d.chunk_count for d in docs),
            documents=docs,
        )

    def ingest_all_documents(self, categories: Optional[Sequence[str]] = None, force: bool = False) -> IngestResponse:
        if self.memory_store is not None:
            self._ensure_memory_preloaded()
        summary = ingest_documents(
            documents_dir=self.settings.rag_documents_dir,
            categories=categories,
            force_reingest=force,
            embedding_service=self.embedding_service,
            engine=self.engine,
            memory_store=self.memory_store,
            initialize_db=(self.memory_store is None),
        )
        return IngestResponse(
            storage_backend=self.storage_backend,
            discovered=summary.discovered,
            ingested=summary.ingested,
            skipped_unchanged=summary.skipped_unchanged,
            skipped_duplicates=summary.skipped_duplicates,
            failed=summary.failed,
            total_chunks=summary.total_chunks,
            warnings=self._dev_mode_warnings() + summary.warnings,
            errors=summary.errors,
        )

    def upload_and_ingest_document(
        self,
        filename: str,
        content: bytes,
        category: str,
        tier: str = "demo",
        version: str = "1.0",
        effective_date: Optional[str] = None,
        verification_status: str = "synthetic_demo",
        asset_types: Optional[Sequence[str]] = None,
        force_reingest: bool = False,
    ) -> UploadDocumentResponse:
        if self.memory_store is not None:
            self._ensure_memory_preloaded()

        norm_tier = tier.strip().lower()
        if norm_tier not in DOCUMENT_TIERS:
            raise ValueError(f"Unknown tier '{tier}'. Allowed: {', '.join(DOCUMENT_TIERS)}")

        norm_category = category.strip().lower()
        if norm_category not in DOCUMENT_CATEGORIES:
            raise ValueError(f"Unknown category '{category}'. Allowed: {', '.join(DOCUMENT_CATEGORIES)}")

        safe_name = _sanitize_filename(filename)
        suffix = Path(safe_name).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
        if not content:
            raise ValueError("Uploaded file is empty")

        docs_root = Path(self.settings.rag_documents_dir).resolve()
        target_dir = (docs_root / norm_tier / norm_category).resolve()
        if not str(target_dir).startswith(str(docs_root)):
            raise ValueError("Invalid target directory path")
        target_dir.mkdir(parents=True, exist_ok=True)

        target_path = target_dir / safe_name
        target_path.write_bytes(content)

        meta = {
            "version": version.strip() or "1.0",
            "effective_date": effective_date.strip() if effective_date and effective_date.strip() else None,
            "verification_status": verification_status.strip().lower() or ("approved" if norm_tier == "approved" else "synthetic_demo"),
            "asset_types": [a.strip().lower() for a in (asset_types or []) if a.strip()],
        }
        target_path.with_suffix(target_path.suffix + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        loaded_doc = load_single_document(target_path, docs_root)
        if loaded_doc is None:
            raise ValueError(f"Failed to load uploaded document '{safe_name}'")

        loaded_doc, guard_warnings = validate_document_for_ingestion(loaded_doc)

        if self.memory_store is None:
            init_vector_db(engine=self.engine)

        pages = extract_document_text(loaded_doc)
        chunks = create_chunks(loaded_doc, pages)
        if not chunks:
            raise ValueError(f"No extractable text found in '{safe_name}'")

        vectors = generate_embeddings(
            [build_embedding_input(c) for c in chunks],
            input_type="document",
            embedding_service=self.embedding_service,
        )
        for chunk, vec in zip(chunks, vectors):
            chunk.embedding = vec

        warnings = self._dev_mode_warnings() + guard_warnings
        for chunk in chunks:
            signals = chunk.extra_metadata.get("untrusted_injection_signals")
            if signals:
                warnings.append(f"Prompt-injection signal(s) {signals} flagged in '{loaded_doc.relative_path}' (page {chunk.page_number}).")

        if self.memory_store is not None:
            existing = self.memory_store.get_document(loaded_doc.document_id)
            stored, count = self.memory_store.upsert(loaded_doc, chunks, page_count=len(pages), force_reingest=force_reingest)
            doc_info = next((d for d in self.memory_store.list_documents() if d.document_id == loaded_doc.document_id), None)
        else:
            existing = next((d for d in list_stored_documents(engine=self.engine) if d.document_id == loaded_doc.document_id), None)
            stored, count = store_vectors(loaded_doc, chunks, page_count=len(pages), engine=self.engine, force_reingest=force_reingest)
            doc_info = next((d for d in list_stored_documents(engine=self.engine) if d.document_id == loaded_doc.document_id), None)

        if doc_info is None:
            doc_info = DocumentInfo(
                document_id=loaded_doc.document_id,
                document_name=loaded_doc.document_name,
                relative_path=loaded_doc.relative_path,
                category=loaded_doc.category,
                file_type=loaded_doc.file_type,
                version=loaded_doc.version,
                effective_date=loaded_doc.effective_date,
                verification_status=loaded_doc.verification_status,
                draft_status=loaded_doc.draft_status,
                asset_types=list(loaded_doc.asset_types),
                page_count=len(pages),
                chunk_count=count,
                is_active=loaded_doc.is_active,
            )

        if stored:
            status_val, msg = "ingested", f"Uploaded and ingested '{loaded_doc.relative_path}' ({len(pages)} pages, {count} chunks)."
        elif existing is not None:
            status_val, msg = "skipped_unchanged", f"Document '{loaded_doc.relative_path}' already ingested with identical content."
        else:
            status_val, msg = "skipped_duplicate", f"Duplicate content detected for '{loaded_doc.relative_path}'; skipped duplicate vectors."

        return UploadDocumentResponse(status=status_val, message=msg, document=doc_info, warnings=warnings)

    def delete_document(self, document_id: str, delete_file: bool = False) -> Optional[DeleteDocumentResponse]:
        if self.memory_store is not None:
            self._ensure_memory_preloaded()
            existing = self.memory_store.get_document(document_id)
            if existing is None:
                return None
            rel_path = existing.relative_path
            self.memory_store.delete_document(document_id)
        else:
            deleted, rel_path = delete_stored_document(document_id, engine=self.engine)
            if not deleted:
                return None

        file_deleted = False
        if delete_file and rel_path:
            docs_root = Path(self.settings.rag_documents_dir).resolve()
            file_path = (docs_root / rel_path).resolve()
            if str(file_path).startswith(str(docs_root)) and file_path.is_file():
                file_path.unlink()
                file_deleted = True
            sidecar = file_path.with_suffix(file_path.suffix + ".meta.json")
            if str(sidecar).startswith(str(docs_root)) and sidecar.is_file():
                sidecar.unlink()

        return DeleteDocumentResponse(status="deleted", document_id=document_id, file_deleted=file_deleted)

    def query(self, request: RAGQueryRequest) -> RAGQueryResponse:
        if self.memory_store is not None:
            self._ensure_memory_preloaded()

        results = retrieve_relevant_chunks(
            question=request.question,
            agent=request.agent,
            category=request.category or request.context.category,
            asset_type=request.context.asset_type,
            rule_type=request.context.rule_type,
            top_k=request.top_k,
            include_outdated=request.context.include_outdated,
            min_similarity=self.settings.rag_similarity_threshold,
            embedding_service=self.embedding_service,
            engine=self.engine,
            memory_store=self.memory_store,
        )

        if not results:
            return RAGQueryResponse(
                status="insufficient_evidence",
                question=request.question,
                agent=request.agent,
                response_mode=request.response_mode,
                answer=INSUFFICIENT_EVIDENCE_MESSAGE if request.response_mode == "answer" else None,
                evidence_found=False,
                citations=[],
                retrieved_chunks=[],
                warnings=self._dev_mode_warnings() + ["No chunks met the minimum relevance threshold."],
            )

        warnings = self._dev_mode_warnings() + detect_document_warnings(results)
        citations = build_citations(results)
        chunk_payloads = build_chunk_payloads(results)

        if request.response_mode == "retrieve":
            return RAGQueryResponse(
                status="success",
                question=request.question,
                agent=request.agent,
                response_mode="retrieve",
                answer=None,
                evidence_found=True,
                citations=citations,
                retrieved_chunks=chunk_payloads,
                warnings=warnings,
            )

        context_text, _ = build_context(results)
        answer, answer_mode = self.llm_service.generate(
            question=request.question,
            context_text=context_text,
            agent=request.agent,
            query_context=request.context,
            warnings=warnings,
            citations=citations,
            chunk_payloads=chunk_payloads,
        )
        if answer_mode == "grounded_summary":
            warnings.append("ANSWER_MODE=grounded_summary")
        elif answer_mode == "llm":
            warnings.append("ANSWER_MODE=llm")
        return RAGQueryResponse(
            status="success",
            question=request.question,
            agent=request.agent,
            response_mode="answer",
            answer=answer,
            evidence_found=True,
            citations=citations,
            retrieved_chunks=chunk_payloads,
            warnings=warnings,
        )


_default_rag_service: Optional[RAGService] = None


def get_rag_service() -> RAGService:
    global _default_rag_service
    if _default_rag_service is None:
        _default_rag_service = RAGService()
    return _default_rag_service
