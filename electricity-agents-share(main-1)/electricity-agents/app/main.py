"""FastAPI application entrypoint using the provided `electricity_ml` package."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import PROJECT_ROOT, get_settings
from app.database.kurnool_loader import load_kurnool_dataset
from app.database.seed import seed_database
from app.ml.provider import get_official_model_statuses
from app.routes import correct_routes, forecast_routes, health, ps03_routes, run_routes, v6_routes
from migrations.migrate import run_migrations

logger = logging.getLogger(__name__)


def bootstrap_runtime() -> None:
    """Run idempotent migrations, seed databases, and verify `electricity_ml` artifacts."""
    settings = get_settings()
    run_migrations()
    if settings.seed_on_startup:
        seed_database()
        kurnool_dir = PROJECT_ROOT / "data" / "kurnool"
        if (kurnool_dir / "Feeder_Load_Hourly.csv").exists():
            load_kurnool_dataset()

    status = get_official_model_statuses()
    if status["all_loaded"]:
        logger.info(
            "Loaded official electricity_ml package (%d models, %d indexed evidence records).",
            len(status["models"]),
            status["evidence_registry_count"],
        )
    else:
        logger.warning("One or more electricity_ml model artifacts missing under %s", status["models_dir"])


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    bootstrap_runtime()
    logger.info("%s v%s ready (ML provider: electricity_ml).", settings.app_name, settings.app_version)
    yield


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend multi-agent orchestration API for PS03 electricity distribution, "
            "powered exclusively by the provided `electricity_ml` package (Models 1–5 + "
            "1,150-record evidence registry). No RAG and no bundled frontend."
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

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error_type": type(exc).__name__},
        )

    app.include_router(health.router)
    app.include_router(forecast_routes.router)
    app.include_router(ps03_routes.router)
    app.include_router(v6_routes.router)
    app.include_router(correct_routes.router)
    app.include_router(run_routes.router)

    @app.get("/", tags=["Root"])
    def root() -> dict[str, object]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "ml_provider": "electricity_ml (provided package)",
            "docs_url": "/docs",
            "openapi_url": "/openapi.json",
            "health_url": "/health",
            "api_prefix": "/api/v1",
            "notes": "Uses provided electricity_ml package unmodified. RAG and frontend omitted.",
        }

    return app


app = create_app()
