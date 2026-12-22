from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.repositories import AssetRepository
from app.dependencies import get_db

router = APIRouter(prefix="/assets", tags=["Assets"])


@router.get("/substations", response_model=List[Dict[str, Any]])
def list_substations(db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_substations()


@router.get("/feeders", response_model=List[Dict[str, Any]])
def list_feeders(substation_id: Optional[str] = None, db: Session = Depends(get_db)) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_feeders(substation_id=substation_id)


@router.get("/transformers", response_model=List[Dict[str, Any]])
def list_transformers(
    feeder_id: Optional[str] = None,
    substation_id: Optional[str] = None,
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_transformers(feeder_id=feeder_id, substation_id=substation_id)


@router.get("", response_model=List[Dict[str, Any]])
def list_assets(
    asset_type: Optional[str] = Query(default=None, pattern="^(substation|feeder|transformer)$"),
    zone: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_assets(asset_type=asset_type, zone=zone, limit=limit)


@router.get("/{asset_id}", response_model=Dict[str, Any])
def get_asset(asset_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    asset = AssetRepository(db).get_asset_by_id(asset_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    return asset


@router.get("/{asset_id}/telemetry", response_model=List[Dict[str, Any]])
def get_asset_telemetry(
    asset_id: str,
    limit: int = Query(default=168, ge=1, le=720),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    repo = AssetRepository(db)
    asset = repo.get_asset_by_id(asset_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    if asset["asset_type"] == "feeder":
        return repo.get_feeder_telemetry(feeder_id=asset["asset_id"], limit=limit)
    if asset["asset_type"] == "transformer":
        return repo.get_dt_telemetry(transformer_id=asset["asset_id"], limit=limit)
    return []
