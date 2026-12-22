"""ML forecasting, overload, anomaly, outage-risk, and evidence endpoints backed by `electricity_ml`."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from app.database.kurnool_repository import NetworkRiskRepository
from app.ml.provider import (
    build_feeder_horizon_forecast,
    get_official_model_statuses,
    get_transformer_forecast_view,
)
from electricity_ml.agent_tools import (
    get_anomalies,
    get_evidence,
    get_feeder_forecast,
    get_model_performance,
    get_outage_risks,
    get_overload_alerts,
    get_transformer_forecast,
)

router = APIRouter(prefix="/api/v1/forecast", tags=["ML & Forecasting (electricity_ml)"])


@router.get("/models")
def get_models_status() -> dict[str, Any]:
    """Inspect all 5 models inside the provided `electricity_ml` package."""
    return get_official_model_statuses()


@router.get("/performance")
def model_performance() -> dict[str, Any]:
    """Return full `electricity_ml/models/model_metadata.json` metrics and splits."""
    return get_model_performance()


@router.get("/feeders")
def feeder_next_hour(feeder_id: str | None = Query(default=None)) -> dict[str, Any]:
    """Model 1 (`FeederDemandRandomForest`): next-hour kVA forecast."""
    return get_feeder_forecast(feeder_id=feeder_id)


@router.get("/transformers")
def transformer_next_day(
    transformer_id: str | None = Query(default=None),
    feeder_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Model 2 (`TransformerDemandResidualRandomForest`): next-day peak kVA forecast."""
    return get_transformer_forecast(transformer_id=transformer_id, feeder_id=feeder_id)


@router.get("/overload-alerts")
def overload_alerts(
    risk_level: str | None = Query(default=None),
    transformer_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Model 3 (`OverloadIntelligenceEngine`): POL01 overload alerts."""
    return get_overload_alerts(risk_level=risk_level, transformer_id=transformer_id)


@router.get("/anomalies")
def anomalies(
    asset_type: str | None = Query(default=None),
    asset_id: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    """Model 4 (`IsolationForest`): statistical outliers (NOT proof of failure or theft)."""
    return get_anomalies(asset_type=asset_type, asset_id=asset_id, limit=limit)


@router.get("/outage-risks")
def outage_risks(
    risk_level: str | None = Query(default=None),
    transformer_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Model 5 (`EvidenceBasedOutageRiskEngine`): qualitative outage risk (NO probabilities)."""
    return get_outage_risks(risk_level=risk_level, transformer_id=transformer_id)


@router.get("/evidence/{evidence_id}")
def evidence_lookup(evidence_id: str) -> dict[str, Any]:
    """Resolve any supporting_evidence_id back to its original CSV table & row."""
    try:
        return get_evidence(evidence_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/demand")
def demand_horizon(
    asset_id: str = Query(default="KUR-F01"),
    horizon_hours: int = Query(default=24, ge=1, le=720),
) -> dict[str, Any]:
    """Multi-horizon feeder forecast anchored on `electricity_ml` Model 1."""
    repo = NetworkRiskRepository()
    meta = repo.get_feeder(asset_id) or {"feeder_no": asset_id, "rated_capacity_kva": 2500.0}
    hist = repo.get_feeder_hourly(feeder_id=asset_id, limit=240)
    return build_feeder_horizon_forecast(asset_id, meta, hist, horizon_hours=horizon_hours)


@router.post("/overload-risk")
def transformer_overload_view(
    asset_id: str = Query(default="KUR-F04-T02"),
    horizon_days: int = Query(default=1, ge=1, le=30),
) -> dict[str, Any]:
    """Model 2 + Model 3 + Model 5 combined view for a transformer."""
    try:
        return get_transformer_forecast_view(transformer_id=asset_id, horizon_days=horizon_days)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
