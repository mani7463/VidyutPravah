"""FastAPI routes backed by the uploaded `data/correct_datasets/` dataset and `models/correct/`."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.agents.meter_health_agent import MeterHealthAgent
from app.agents.overload_mitigation_advisor import OverloadMitigationAdvisor
from app.ml.correct_provider import (
    analyze_correct_f12,
    cluster_correct_complaints,
    get_correct_models_status,
    get_correct_summary,
    list_correct_employees_masked,
    predict_correct_feeder,
    predict_correct_transformer,
    search_correct_consumers_masked,
)
from app.schemas.meter_health import MeterHealthRequest, MeterHealthResponse
from app.schemas.overload_mitigation import OverloadMitigationRequest, OverloadMitigationResponse

router = APIRouter(prefix="/api/v1/correct", tags=["Correct Datasets (Trained & Privacy-Safe)"])


class CorrectFeederReq(BaseModel):
    feeder_id: str = "KUR-F01"
    horizon_hours: int = Field(default=24, ge=1, le=720)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class CorrectTxReq(BaseModel):
    transformer_id: str = "KUR-DT-01"
    horizon_days: int = Field(default=7, ge=1, le=30)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


@router.get("/summary")
def correct_summary() -> dict[str, Any]:
    return get_correct_summary()


@router.get("/models")
def correct_models() -> dict[str, Any]:
    return get_correct_models_status()


@router.get("/consumers/search")
def correct_consumers(q: str = Query(default=""), limit: int = Query(default=30, ge=1, le=400)) -> list[dict[str, Any]]:
    return search_correct_consumers_masked(query=q, limit=limit)


@router.get("/employees")
def correct_employees(available_only: bool = Query(default=False)) -> list[dict[str, Any]]:
    return list_correct_employees_masked(available_only=available_only)


@router.post("/forecast/feeder")
def correct_feeder_fc(payload: CorrectFeederReq) -> dict[str, Any]:
    try:
        return predict_correct_feeder(payload.feeder_id, payload.horizon_hours, payload.temperature_delta_c)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/forecast/transformer")
def correct_tx_fc(payload: CorrectTxReq) -> dict[str, Any]:
    try:
        return predict_correct_transformer(payload.transformer_id, payload.horizon_days, payload.temperature_delta_c)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/overload-mitigation", response_model=OverloadMitigationResponse)
async def correct_overload_mitigation(payload: CorrectFeederReq) -> OverloadMitigationResponse:
    try:
        fc = predict_correct_feeder(payload.feeder_id, payload.horizon_hours, payload.temperature_delta_c)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return await OverloadMitigationAdvisor().advise(
        OverloadMitigationRequest(
            asset_id=payload.feeder_id,
            asset_type="feeder",
            horizon_hours=payload.horizon_hours,
            rated_capacity_kva=fc["rated_capacity_kva"],
            current_load_kva=fc["current_load_kva"],
            predicted_peak_kva=fc["peak_load_kva"],
        )
    )


@router.post("/complaints/cluster")
def correct_complaints_cluster(feeder_id: str | None = Query(default=None)) -> dict[str, Any]:
    return cluster_correct_complaints(feeder_id=feeder_id)


@router.post("/scenarios/f12")
def correct_f12() -> dict[str, Any]:
    return analyze_correct_f12()


@router.post("/meter-health", response_model=MeterHealthResponse)
async def correct_meter_health(payload: MeterHealthRequest | None = None) -> MeterHealthResponse:
    return await MeterHealthAgent().analyze(payload or MeterHealthRequest())
