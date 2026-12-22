from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ComplaintCreate(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=64)
    category: str = Field(..., min_length=1, max_length=64)
    description: str = Field(..., min_length=5, max_length=2000)
    location_text: Optional[str] = Field(default=None, max_length=500)
    village: Optional[str] = None
    street: Optional[str] = None
    landmark: Optional[str] = None
    language: str = Field(default="en", description="en | te | te-Latn")
    reported_asset_id: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None


class ComplaintStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(Submitted|Under Review|In Progress|Resolved)$")
    actor_id: str = Field(..., min_length=1)
    actor_role: str = Field(..., pattern="^(employee|administrator|engineer)$")
    note: Optional[str] = None


class ComplaintRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    complaint_id: str
    customer_id: Optional[str] = None
    masked_consumer_name: Optional[str] = None
    reported_asset_id: Optional[str] = None
    mapped_feeder_id: Optional[str] = None
    mapped_transformer_id: Optional[str] = None
    event_id: Optional[str] = None
    category: str
    description: str
    language: str = "en"
    village: Optional[str] = None
    street: Optional[str] = None
    landmark: Optional[str] = None
    location_text: Optional[str] = None
    status: str
    review_status: str = "OK"
    has_conflict: bool = False
    reported_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None


class ComplaintAnalyzeRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=2000)
    asset_id: Optional[str] = None
    locale: str = Field(default="en", pattern="^(en|te|te-Latn)$")
    complaint_ids: List[str] = Field(default_factory=list)
    as_of: Optional[str] = None


class ComplaintAnalyzeResponse(BaseModel):
    request_id: str
    status: str
    verified_facts: List[Dict[str, Any]] = Field(default_factory=list)
    predictions: List[Dict[str, Any]] = Field(default_factory=list)
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    requires_review: bool = True
    service_mode: str = "mock"
