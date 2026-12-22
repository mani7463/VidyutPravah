"""Retrieval and grounded answer query routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.schemas import RAGQueryRequest, RAGQueryResponse, RetrieveOnlyRequest
from app.service import RAGService, get_rag_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/rag", tags=["Retrieval & Query"])


@router.post(
    "/retrieve",
    response_model=RAGQueryResponse,
    summary="Retrieve relevant chunks and citations without calling the LLM",
)
def retrieve_rag(
    payload: RetrieveOnlyRequest,
    service: RAGService = Depends(get_rag_service),
) -> RAGQueryResponse:
    query_req = RAGQueryRequest(
        question=payload.question,
        agent=payload.agent,
        context=payload.context,
        category=payload.category,
        top_k=payload.top_k,
        response_mode="retrieve",
    )
    try:
        return service.query(query_req)
    except Exception as exc:
        logger.exception("Unexpected error processing /api/rag/retrieve")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to retrieve documents: {exc}") from exc


@router.post(
    "/query",
    response_model=RAGQueryResponse,
    summary="Query the electricity distribution RAG knowledge layer",
)
def query_rag(
    payload: RAGQueryRequest,
    service: RAGService = Depends(get_rag_service),
) -> RAGQueryResponse:
    try:
        return service.query(payload)
    except RuntimeError as exc:
        logger.warning("RAG runtime error: %s", exc)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error processing /api/rag/query")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to process RAG query.") from exc
