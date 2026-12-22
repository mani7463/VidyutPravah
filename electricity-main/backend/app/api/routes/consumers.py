from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.repositories import AssetRepository, ConsumerRepository
from app.dependencies import get_db, require_roles

router = APIRouter(prefix="/consumers", tags=["Consumers"])


@router.get("/me", response_model=Dict[str, Any])
def get_my_consumer_profile(
    user: Dict[str, Any] = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    repo = ConsumerRepository(db)
    consumer = repo.get_by_service_number(user["sub"])
    if not consumer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consumer account not found.")

    asset_repo = AssetRepository(db)
    feeder = asset_repo.get_asset_by_id(consumer.baseline_feeder_id) if consumer.baseline_feeder_id else None
    dt = asset_repo.get_asset_by_id(consumer.transformer_id) if consumer.transformer_id else None
    return {
        "service_number": consumer.service_number,
        "name": consumer.name,
        "masked_name": consumer.masked_name,
        "area": consumer.area,
        "substation_id": consumer.substation_id,
        "feeder_id": consumer.baseline_feeder_id,
        "transformer_id": consumer.transformer_id,
        "consumer_category": consumer.consumer_category,
        "connection_phase": consumer.connection_phase,
        "sanctioned_load_kw": consumer.sanctioned_load_kw,
        "connection_status": consumer.connection_status,
        "latitude": consumer.latitude,
        "longitude": consumer.longitude,
        "feeder_status": feeder,
        "transformer_status": dt,
    }


@router.get("", response_model=List[Dict[str, Any]])
def list_consumers(
    q: Optional[str] = Query(default=None),
    feeder_id: Optional[str] = None,
    transformer_id: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=400),
    _user: Dict[str, Any] = Depends(require_roles("employee", "administrator")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """RBAC-protected & always masked in shared views (TEST-23)."""
    return ConsumerRepository(db).list_masked(
        query=q, feeder_id=feeder_id, transformer_id=transformer_id, limit=limit
    )


@router.get("/{service_number}", response_model=Dict[str, Any])
def get_consumer(
    service_number: str,
    user: Dict[str, Any] = Depends(require_roles("customer", "employee", "administrator")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    if user.get("role") == "customer" and user.get("sub") != service_number:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Consumers may only view their own service account.")
    row = ConsumerRepository(db).get_by_service_number(service_number)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Consumer '{service_number}' not found.")
    return ConsumerRepository.to_masked_dict(row)
