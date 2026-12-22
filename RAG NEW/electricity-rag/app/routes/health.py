"""Health check route."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.schemas import HealthResponse
from app.service import RAGService, get_rag_service

router = APIRouter(prefix="/api/rag", tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check RAG backend, embedding provider, and corpus status",
)
def rag_health(service: RAGService = Depends(get_rag_service)) -> HealthResponse:
    return service.get_health()
