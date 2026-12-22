from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.clients.agent_client import AgentClient
from app.dependencies import get_agent_client, get_request_id

router = APIRouter(prefix="/forecasts", tags=["Forecasting"])


class FeederForecastReq(BaseModel):
    feeder_id: str = "KUR-F01"
    horizon_hours: int = Field(default=24, ge=1, le=720)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class TransformerForecastReq(BaseModel):
    transformer_id: str = "KUR-DT-01"
    horizon_days: int = Field(default=7, ge=1, le=30)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class WhatIfReq(BaseModel):
    feeder_id: str = "KUR-F04"
    demand_delta_pct: float = Field(default=15.0, ge=-50.0, le=150.0)
    temperature_delta_c: float = Field(default=3.0, ge=-15.0, le=20.0)
    planned_shutdown_transformer_ids: list[str] = Field(default_factory=list)
    capacity_override_kva: float | None = Field(default=None, gt=0)
    horizon_hours: int = Field(default=24, ge=1, le=720)


@router.post("/feeder", response_model=Dict[str, Any])
async def forecast_feeder(
    payload: FeederForecastReq,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    try:
        return await agent_client.forecast_feeder(
            feeder_id=payload.feeder_id,
            horizon_hours=payload.horizon_hours,
            temperature_delta_c=payload.temperature_delta_c,
            request_id=request_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Forecasting service error: {exc}",
        ) from exc


@router.post("/transformer", response_model=Dict[str, Any])
async def forecast_transformer(
    payload: TransformerForecastReq,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    try:
        return await agent_client.forecast_transformer(
            transformer_id=payload.transformer_id,
            horizon_days=payload.horizon_days,
            temperature_delta_c=payload.temperature_delta_c,
            request_id=request_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Transformer forecasting error: {exc}",
        ) from exc


@router.post("/overload-mitigation", response_model=Dict[str, Any])
async def overload_mitigation(
    payload: FeederForecastReq,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    try:
        return await agent_client.overload_mitigation(
            feeder_id=payload.feeder_id,
            horizon_hours=payload.horizon_hours,
            temperature_delta_c=payload.temperature_delta_c,
            request_id=request_id,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Overload mitigation error: {exc}",
        ) from exc


@router.post("/what-if", response_model=Dict[str, Any])
async def run_what_if(
    payload: WhatIfReq,
    request_id: str = Depends(get_request_id),
    agent_client: AgentClient = Depends(get_agent_client),
) -> Dict[str, Any]:
    try:
        return await agent_client.what_if(payload.model_dump(), request_id=request_id)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"What-if simulation error: {exc}",
        ) from exc
