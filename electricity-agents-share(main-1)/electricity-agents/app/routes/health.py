"""Liveness and readiness endpoints reporting the provided `electricity_ml` Models 1–5."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.config import get_settings
from app.database.connection import check_db_health
from app.ml.provider import SIMULATED_DISCLAIMER, get_official_model_statuses

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check() -> dict[str, Any]:
    """Return service health, DB connectivity, and official electricity_ml model status."""
    settings = get_settings()
    db_ok = check_db_health()
    models_status = get_official_model_statuses()
    overall = "healthy" if (db_ok and models_status["all_loaded"]) else "degraded"

    return {
        "status": overall,
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database_ok": db_ok,
        "ml_provider": models_status["provider"],
        "models_all_loaded": models_status["all_loaded"],
        "evidence_registry_count": models_status["evidence_registry_count"],
        "models": [
            {
                "name": m["model_name"],
                "display_name": m["display_name"],
                "version": m["version"],
                "loaded": m["loaded"],
            }
            for m in models_status["models"]
        ],
        "disclaimer": SIMULATED_DISCLAIMER,
        "integrations": {
            "main_backend_mode": "remote" if settings.main_backend_url.strip() else "standalone_local",
            "llm_provider": settings.llm_provider,
            "rag_enabled": False,
            "frontend_bundled": False,
        },
    }


@router.get("/ready")
def readiness_check() -> dict[str, Any]:
    """Readiness probe verifying database and electricity_ml artifacts are ready."""
    db_ok = check_db_health()
    models_status = get_official_model_statuses()
    if not db_ok or not models_status["all_loaded"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "ready": False,
                "database_ok": db_ok,
                "models_all_loaded": models_status["all_loaded"],
            },
        )
    return {
        "ready": True,
        "database_ok": True,
        "ml_provider": "electricity_ml",
        "models_all_loaded": True,
    }
