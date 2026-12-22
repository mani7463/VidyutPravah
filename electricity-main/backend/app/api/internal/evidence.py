from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.repositories import OperationsRepository
from app.dependencies import get_db, verify_internal_service_token

router = APIRouter(
    prefix="/evidence",
    tags=["Internal (Agents Read-Only)"],
    dependencies=[Depends(verify_internal_service_token)],
)


@router.get("", response_model=List[Dict[str, Any]])
def internal_list_evidence(
    asset_id: Optional[str] = None,
    event_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OperationsRepository(db).list_evidence(asset_id=asset_id, event_id=event_id, limit=limit)
