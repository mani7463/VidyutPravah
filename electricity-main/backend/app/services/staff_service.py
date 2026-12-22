from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.database.repositories import StaffRepository


class StaffService:
    """Read-only staff/roster/skills service. Never dispatches crews automatically."""

    def __init__(self, db: Session):
        self.repo = StaffRepository(db)

    def list_staff(self, area: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        return self.repo.list_staff(area=area, limit=limit)
