from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.repositories import OutageRepository
from app.dependencies import get_db, verify_internal_service_token

router = APIRouter(
    prefix="/outages",
    tags=["Internal (Agents Read-Only)"],
    dependencies=[Depends(verify_internal_service_token)],
)


@router.get("", response_model=List[Dict[str, Any]])
def internal_list_outages(
    feeder_id: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return OutageRepository(db).list_outages(feeder_id=feeder_id, status=status_filter, limit=limit)
