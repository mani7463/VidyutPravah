from contextlib import asynccontextmanager
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.internal import (
    agent_compat,
    assets as internal_assets,
    complaints as internal_complaints,
    evidence as internal_evidence,
    outages as internal_outages,
    staff as internal_staff,
    telemetry as internal_telemetry,
)
from app.api.routes import (
    admin,
    assets,
    assistant,
    auth,
    complaints,
    consumers,
    dashboard,
    forecasting,
    map as map_routes,
    outages,
    tasks as task_routes,
)
from app.config import get_settings
from app.database.connection import check_db_connection
from app.utils.logging import configure_logging, get_logger, request_id_ctx

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "Starting %s v%s (env=%s, agent=%s, rag=%s)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
        settings.agent_api_url,
        settings.rag_api_url,
    )
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "VidyutPravah (PS-03) Main operational gateway backed by PostgreSQL + pgvector. "
        "Connects React (:5173), Multi-Agent & ML Service (:8001), and Centralized RAG Service (:8002)."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:12]}"
    request.state.request_id = req_id
    token = request_id_ctx.set(req_id)
    try:
        response = await call_next(request)
    finally:
        request_id_ctx.reset(token)
    response.headers["X-Request-ID"] = req_id
    return response


@app.get("/health", tags=["Health"])
def health_check() -> dict:
    db_info = check_db_connection()
    return {
        "service": "electricity-main",
        "version": settings.app_version,
        "status": "ok" if db_info.get("connected") else "degraded",
        "environment": settings.app_env,
        "seed_version": settings.seed_version,
        "database": db_info,
        "services": {
            "agent_api_url": settings.agent_api_url,
            "rag_api_url": settings.rag_api_url,
        },
    }


# Public REST API routes under /api/v1 (frontend talks ONLY to these)
for router in (
    auth.router,
    dashboard.router,
    consumers.router,
    complaints.router,
    outages.router,
    forecasting.router,
    assets.router,
    assistant.router,
    admin.router,
    map_routes.router,
    task_routes.router,
):
    app.include_router(router, prefix=settings.api_prefix)

# Internal read-only routes under /internal/v1 (NEVER call Agents back)
for internal_router in (
    internal_assets.router,
    internal_telemetry.router,
    internal_complaints.router,
    internal_outages.router,
    internal_staff.router,
    internal_evidence.router,
):
    app.include_router(internal_router, prefix=settings.internal_prefix)

# Outbound compatibility routes expected by electricity-agents MainBackendClient (/api/...)
app.include_router(agent_compat.router)
