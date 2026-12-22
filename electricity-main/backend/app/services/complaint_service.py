from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy.orm import Session

from app.clients.agent_client import AgentClient
from app.database.models import Complaint
from app.database.repositories import ComplaintRepository
from app.schemas.complaint import ComplaintAnalyzeRequest, ComplaintCreate, ComplaintStatusUpdate


class ComplaintService:
    def __init__(self, db: Session, agent_client: Optional[AgentClient] = None):
        self.repo = ComplaintRepository(db)
        self.agent_client = agent_client

    def list_complaints(
        self,
        query: Optional[str] = None,
        status: Optional[str] = None,
        feeder_id: Optional[str] = None,
        village: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        return self.repo.list_complaints(
            query=query,
            status=status,
            feeder_id=feeder_id,
            village=village,
            limit=limit,
        )

    def get_complaint(self, complaint_id: str) -> Optional[Dict[str, Any]]:
        row = self.repo.get_by_id(complaint_id)
        return self.repo.serialize(row) if row else None

    def create_complaint(self, payload: ComplaintCreate) -> Dict[str, Any]:
        complaint_id = f"VP-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:8].upper()}"
        record = Complaint(
            complaint_id=complaint_id,
            customer_id=payload.customer_id,
            reported_asset_id=payload.reported_asset_id,
            category=payload.category,
            description=payload.description,
            language=payload.language,
            village=payload.village,
            street=payload.street,
            landmark=payload.landmark,
            location_text=payload.location_text,
            lat=payload.lat,
            lng=payload.lng,
            status="Submitted",
            review_status="OK",
            has_conflict=False,
        )
        saved = self.repo.create(record)
        return self.repo.serialize(saved)

    def update_status(
        self,
        complaint_id: str,
        payload: ComplaintStatusUpdate,
    ) -> Optional[Dict[str, Any]]:
        record = self.repo.get_by_id(complaint_id)
        if not record:
            return None
        record.status = payload.status
        if payload.status == "Resolved":
            record.resolved_at = datetime.now(timezone.utc)
        else:
            record.resolved_at = None
        saved = self.repo.create(record)
        return self.repo.serialize(saved)

    async def analyze(
        self,
        payload: ComplaintAnalyzeRequest,
        request_id: str,
    ) -> Dict[str, Any]:
        if not self.agent_client:
            return {
                "request_id": request_id,
                "status": "needs_review",
                "verified_facts": [],
                "predictions": [],
                "recommendations": [],
                "evidence": [],
                "citations": [],
                "warnings": ["Agent client not configured."],
                "requires_review": True,
                "service_mode": "unavailable",
            }
        return await self.agent_client.run_task(
            {
                "request_id": request_id,
                "task": "complaint_analysis",
                "query": payload.query,
                "asset_id": payload.asset_id,
                "locale": payload.locale,
                "as_of": payload.as_of,
                "context": {"complaint_ids": payload.complaint_ids},
            }
        )
