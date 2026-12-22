"""Compatibility routes implementing the exact outbound contracts expected by `electricity-agents`.

Per electricity-agents integration specification p.4:
  GET  /api/assets?zone=
  GET  /api/assets/{asset_id}
  GET  /api/assets/{asset_id}/telemetry?limit=168
  POST /api/complaints/{complaint_id}/status
  POST /api/webhooks/agent-runs
  GET  /api/internal/meters/telemetry
  GET  /api/internal/assets/{asset_id}/mitigation-context
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.repositories import AssetRepository, ComplaintRepository, OperationsRepository
from app.dependencies import get_db

router = APIRouter(prefix="/api", tags=["Agent Service Compatibility"])


class AgentComplaintStatusBody(BaseModel):
    status: str
    priority: Optional[str] = None


@router.get("/assets")
def compat_list_assets(
    zone: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    return AssetRepository(db).list_assets(zone=zone, limit=100)


@router.get("/assets/{asset_id}")
def compat_get_asset(asset_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    asset = AssetRepository(db).get_asset_by_id(asset_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    return asset


@router.get("/assets/{asset_id}/telemetry")
def compat_get_telemetry(
    asset_id: str,
    limit: int = Query(default=168, ge=1, le=720),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    repo = AssetRepository(db)
    asset = repo.get_asset_by_id(asset_id)
    if not asset:
        return []
    if asset["asset_type"] == "feeder":
        return repo.get_feeder_telemetry(asset["asset_id"], limit=limit)
    if asset["asset_type"] == "transformer":
        return repo.get_dt_telemetry(asset["asset_id"], limit=limit)
    return []


@router.post("/complaints/{complaint_id}/status")
def compat_update_complaint(
    complaint_id: str,
    payload: AgentComplaintStatusBody,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    repo = ComplaintRepository(db)
    rec = repo.get_by_id(complaint_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Complaint '{complaint_id}' not found.")
    rec.status = payload.status.upper()
    if payload.priority:
        rec.priority = payload.priority.upper()
    rec = repo.save(rec)
    return ComplaintRepository.serialize(rec)


@router.post("/webhooks/agent-runs")
def compat_webhook_agent_run(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    run_id = str(payload.get("run_id") or "unknown")
    OperationsRepository(db).record_agent_run(
        run_id=run_id,
        mode=payload.get("mode"),
        status=payload.get("status"),
        summary=payload,
    )
    return {"status": "received", "run_id": run_id}


@router.get("/internal/meters/telemetry")
def compat_meter_telemetry(
    meter_id: Optional[str] = None,
    transformer_id: Optional[str] = None,
    feeder_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    # Note: correct datasets/ does not include 30-min smart-meter intervals;
    # returning 404 lets Agent MeterHealthAgent cleanly fall back to
    # fixtures/Smart_Meter_Telemetry.csv (14 meters, 834 rows) per Agents Spec p.8.
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="30-min smart-meter intervals not present in correct datasets/; use Agent fixture fallback.",
    )


@router.get("/internal/assets/{asset_id}/mitigation-context")
def compat_mitigation_context(
    asset_id: str,
    asset_type: str = Query(default="feeder"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    ctx = AssetRepository(db).get_mitigation_context(asset_id=asset_id, asset_type=asset_type)
    if not ctx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found.")
    return ctx
