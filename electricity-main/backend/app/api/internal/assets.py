from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.repositories import AssetRepository
from app.dependencies import get_db, verify_internal_service_token

router = APIRouter(
    prefix="/assets",
    tags=["Internal (Agents Read-Only)"],
    dependencies=[Depends(verify_internal_service_token)],
)


@router.get("", response_model=List[Dict[str, Any]])
def internal_list_assets(
    asset_type: Optional[str] = Query(default=None, pattern="^(substation|feeder|transformer)$"),
    zone: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_assets(asset_type=asset_type, zone=zone, limit=limit)


@router.get("/{asset_id}", response_model=Dict[str, Any])
def internal_get_asset(asset_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    asset = AssetRepository(db).get_asset_by_id(asset_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    return asset
