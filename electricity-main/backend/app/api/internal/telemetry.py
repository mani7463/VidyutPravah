from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.repositories import AssetRepository
from app.dependencies import get_db, verify_internal_service_token

router = APIRouter(
    prefix="/telemetry",
    tags=["Internal (Agents Read-Only)"],
    dependencies=[Depends(verify_internal_service_token)],
)


@router.get("", response_model=List[Dict[str, Any]])
def internal_get_telemetry(
    asset_id: str = Query(...),
    limit: int = Query(default=168, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    repo = AssetRepository(db)
    asset = repo.get_asset_by_id(asset_id)
    if not asset:
        return []
    if asset["asset_type"] == "feeder":
        return repo.get_feeder_telemetry(asset["asset_id"], limit=limit)
    if asset["asset_type"] == "transformer":
        return repo.get_dt_telemetry(asset["asset_id"], limit=limit)
    return []
