"""Document upload, ingestion, listing, and deletion routes."""

from __future__ import annotations

import logging
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.schemas import (
    DeleteDocumentResponse,
    DocumentListResponse,
    IngestRequest,
    IngestResponse,
    UploadDocumentResponse,
)
from app.service import RAGService, get_rag_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/rag", tags=["Document Ingestion"])

TierLiteral = Literal["approved", "demo"]
CategoryLiteral = Literal[
    "network_mapping",
    "operating_limits",
    "maintenance",
    "fault_outage",
    "escalation",
    "communication",
    "field_verification",
]


@router.post(
    "/documents/upload",
    response_model=UploadDocumentResponse,
    summary="Upload and ingest a document (PDF, DOCX, TXT, MD)",
)
async def upload_document(
    file: UploadFile = File(...),
    category: CategoryLiteral = Form(...),
    tier: TierLiteral = Form(default="demo", description="'approved' or 'demo' folder under documents/"),
    version: str = Form(default="1.0"),
    effective_date: Optional[str] = Form(default=None),
    verification_status: str = Form(default="synthetic_demo"),
    asset_types: Optional[str] = Form(default=None, description="Comma-separated, e.g. 'transformer,feeder'"),
    force_reingest: bool = Form(default=False),
    service: RAGService = Depends(get_rag_service),
) -> UploadDocumentResponse:
    try:
        raw_bytes = await file.read()
        parsed_assets = [a.strip() for a in asset_types.split(",") if a.strip()] if asset_types else []
        return service.upload_and_ingest_document(
            filename=file.filename or "",
            content=raw_bytes,
            category=category,
            tier=tier,
            version=version,
            effective_date=effective_date,
            verification_status=verification_status,
            asset_types=parsed_assets,
            force_reingest=force_reingest,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error uploading document")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to upload/ingest document: {exc}") from exc


@router.post(
    "/documents/ingest",
    response_model=IngestResponse,
    summary="Scan documents/approved/ and documents/demo/ and ingest changes",
)
def ingest_folder(
    payload: IngestRequest = IngestRequest(),
    service: RAGService = Depends(get_rag_service),
) -> IngestResponse:
    try:
        return service.ingest_all_documents(categories=payload.categories, force=payload.force)
    except Exception as exc:
        logger.exception("Unexpected error running folder ingestion")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to ingest documents: {exc}") from exc


@router.get(
    "/documents",
    response_model=DocumentListResponse,
    summary="List all ingested documents and chunk counts",
)
def list_documents(service: RAGService = Depends(get_rag_service)) -> DocumentListResponse:
    try:
        return service.list_documents()
    except Exception as exc:
        logger.exception("Unexpected error listing documents")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to list documents: {exc}") from exc


@router.delete(
    "/documents/{document_id}",
    response_model=DeleteDocumentResponse,
    summary="Delete an ingested document and its vector chunks",
)
def delete_document(
    document_id: str,
    delete_file: bool = Query(default=False),
    service: RAGService = Depends(get_rag_service),
) -> DeleteDocumentResponse:
    try:
        result = service.delete_document(document_id=document_id, delete_file=delete_file)
        if result is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document '{document_id}' not found")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unexpected error deleting document %s", document_id)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to delete document: {exc}") from exc
