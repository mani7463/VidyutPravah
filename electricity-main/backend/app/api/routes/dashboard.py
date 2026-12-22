from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.clients.agent_client import AgentClient
from app.clients.rag_client import RagClient
from app.config import Settings, get_settings
from app.database.connection import check_db_connection
from app.database.repositories import AssetRepository
from app.dependencies import get_agent_client, get_db, get_rag_client

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=Dict[str, Any])
async def get_dashboard(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    agent_client: AgentClient = Depends(get_agent_client),
    rag_client: RagClient = Depends(get_rag_client),
) -> Dict[str, Any]:
    db_info = check_db_connection()
    repo = AssetRepository(db)
    counts = repo.count_summary() if db_info.get("connected") else {}
    breakdown = repo.get_risk_breakdown() if db_info.get("connected") else {}
    agent_health = await agent_client.health()
    rag_health = await rag_client.health()
    return {
        "seed_version": settings.seed_version,
        "database_connected": bool(db_info.get("connected")),
        "data_status": "seeded" if counts.get("feeders", 0) > 0 else "empty_awaiting_seed",
        "counts": counts,
        "breakdown": breakdown,
        "risk_bands": {
            "LOW": f"< {settings.risk_medium_threshold_pct}%",
            "MEDIUM": f"{settings.risk_medium_threshold_pct}% to < {settings.risk_high_threshold_pct}%",
            "HIGH": f">= {settings.risk_high_threshold_pct}%",
            "source": settings.risk_threshold_source,
            "is_mock_threshold": True,
        },
        "assumed_power_factor": settings.assumed_power_factor,
        "services": {
            "agents": agent_health,
            "rag": rag_health,
        },
        "warnings": [
            "Synthetic Kurnool dataset (correct datasets) — risk bands 70%/90% are demo thresholds, not official utility limits.",
            "No automated crew dispatch, switching, or unverified restoration claims are enabled.",
        ],
    }
