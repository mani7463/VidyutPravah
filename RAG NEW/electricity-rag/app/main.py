"""FastAPI entrypoint for the Electricity Distribution RAG service.

Run locally from `electricity-rag/`:
    python -m app.main
or:
    uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload

Swagger UI: http://localhost:8001/docs
"""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from app.config import get_settings
from app.routes import health, ingest_routes, query_routes

app = FastAPI(
    title="Electricity Distribution RAG Service",
    description=(
        "Independent Retrieval-Augmented Generation (RAG) API with document approval "
        "guards, upload/ingestion, listing, deletion, retrieval, grounded query, and health."
    ),
    version="2.0.0",
)

app.include_router(health.router)
app.include_router(ingest_routes.router)
app.include_router(query_routes.router)


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.rag_api_port, reload=False)
