from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    service: str = "electricity-main"
    version: str
    status: str
    environment: str
    seed_version: str
    use_mock_services: bool
    database: Dict[str, Any]
    downstream_config: Dict[str, str]


class DashboardSummary(BaseModel):
    seed_version: str
    database_connected: bool
    data_status: str
    counts: Dict[str, int]
    risk_bands: Dict[str, Any]
    assumed_power_factor: float
    warnings: List[str] = Field(default_factory=list)


class AssetSummary(BaseModel):
    asset_id: str
    asset_type: str
    name: Optional[str] = None
    parent_id: Optional[str] = None
    area: Optional[str] = None
    rated_capacity_kva: Optional[float] = None
    assumed_power_factor: float = 0.92
    limit_source: Optional[str] = None
    has_capacity_conflict: bool = False
    connected_consumer_count: Optional[int] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ConsumerMaskedRead(BaseModel):
    customer_id: str
    meter_no: Optional[str] = None
    masked_name: str
    masked_contact: str
    substation_id: Optional[str] = None
    feeder_id: Optional[str] = None
    transformer_id: Optional[str] = None
    village: Optional[str] = None
    street: Optional[str] = None
    landmark: Optional[str] = None
    tariff_category: Optional[str] = None
    is_critical_service: bool = False
    mapping_conflict: bool = False


class StaffMaskedRead(BaseModel):
    staff_id: str
    name: str
    role: str
    qualification_level: str
    department: Optional[str] = None
    masked_contact: str
    is_mock_record: bool = True
    availability_status: Optional[str] = None
    assigned_feeder_ids: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
