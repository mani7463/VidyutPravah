"""FastAPI routes serving models trained on the Kurnool V6 365-day dataset."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.agents.overload_mitigation_advisor import OverloadMitigationAdvisor
from app.ml.v6_provider import (
    evaluate_meter_agent_blind_on_v6_demo,
    get_v6_models_status,
    predict_v6_feeder,
    predict_v6_transformer,
)
from app.schemas.overload_mitigation import OverloadMitigationRequest, OverloadMitigationResponse

router = APIRouter(prefix="/api/v1/v6", tags=["Kurnool V6 Trained Models (365-day)"])


class V6FeederReq(BaseModel):
    feeder_id: str = "KUR-F01"
    horizon_hours: int = Field(default=24, ge=1, le=720)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class V6TxReq(BaseModel):
    transformer_id: str = "KUR-DT-01"
    horizon_days: int = Field(default=7, ge=1, le=30)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


@router.get("/models")
def v6_models_status() -> dict[str, Any]:
    return get_v6_models_status()


@router.post("/forecast/feeder")
def v6_feeder_forecast(payload: V6FeederReq) -> dict[str, Any]:
    try:
        return predict_v6_feeder(payload.feeder_id, payload.horizon_hours, payload.temperature_delta_c)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/forecast/transformer")
def v6_transformer_forecast(payload: V6TxReq) -> dict[str, Any]:
    try:
        return predict_v6_transformer(payload.transformer_id, payload.horizon_days, payload.temperature_delta_c)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/overload-mitigation", response_model=OverloadMitigationResponse)
async def v6_overload_mitigation(payload: V6FeederReq) -> OverloadMitigationResponse:
    """Run OverloadMitigationAdvisor fed directly by the V6-trained feeder model."""
    try:
        fc = predict_v6_feeder(payload.feeder_id, payload.horizon_hours, payload.temperature_delta_c)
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
            weather_temp_c=None,
        )
    )


@router.post("/meter-health/demo-eval")
async def v6_meter_demo_eval() -> dict[str, Any]:
    """Blind evaluation of MeterHealthAgent on V6's 96 held-out customer_meter_interval_demo rows."""
    return await evaluate_meter_agent_blind_on_v6_demo()
