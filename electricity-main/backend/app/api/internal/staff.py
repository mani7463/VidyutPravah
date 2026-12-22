from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.repositories import EmployeeRepository
from app.dependencies import get_db, verify_internal_service_token

router = APIRouter(
    prefix="/staff",
    tags=["Internal (Agents Read-Only)"],
    dependencies=[Depends(verify_internal_service_token)],
)


@router.get("", response_model=List[Dict[str, Any]])
def internal_list_staff(
    substation_id: Optional[str] = None,
    available_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return EmployeeRepository(db).list_employees(
        substation_id=substation_id, available_only=available_only, limit=limit
    )
