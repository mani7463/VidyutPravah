"""PS03 Kurnool API routes backed exclusively by the provided `electricity_ml` package."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.agents.ps03_agents import (
    ComplaintFieldCoordinationAgent,
    DemandNetworkRiskAgent,
    PS03Coordinator,
    analyze_scenario_f12,
    run_what_if_analysis,
)
from app.agents.ps03_evaluations import run_all_25_evaluations
from app.database.kurnool_repository import (
    ComplaintFieldRepository,
    NetworkRiskRepository,
)
from app.ml.provider import (
    build_feeder_horizon_forecast,
    detect_consumer_meter_anomalies,
    get_transformer_forecast_view,
)
from app.tools.multilingual import cluster_complaints_with_evidence
from electricity_ml.agent_tools import (
    get_anomalies,
    get_evidence,
    get_feeder_forecast,
    get_model_performance,
    get_outage_risks,
    get_overload_alerts,
    get_transformer_forecast,
)

router = APIRouter(prefix="/api/v1", tags=["PS03 Kurnool Agents & electricity_ml"])


class FeederForecastReq(BaseModel):
    feeder_id: str = "KUR-F01"
    horizon_hours: int = Field(default=24, ge=1, le=720, description="Supports 24 (1d), 168 (7d), and 720 (30d).")
    holiday_event_flag: bool = False
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class TransformerForecastReq(BaseModel):
    transformer_id: str = "KUR-F04-T02"
    horizon_days: int = Field(default=7, ge=1, le=30)
    temperature_delta_c: float = Field(default=0.0, ge=-15.0, le=20.0)


class PS03CoordinateReq(BaseModel):
    feeder_id: str | None = "KUR-F04"
    transformer_id: str | None = None
    area: str | None = None
    event_id: str | None = None
    horizon_hours: int = Field(default=24, ge=1, le=720)
    holiday_event_flag: bool = False
    required_staff_level: int = Field(default=2, ge=1, le=3)
    external_rag_citations: list[dict[str, Any]] | None = None


class WhatIfReq(BaseModel):
    feeder_id: str = "KUR-F04"
    demand_delta_pct: float = Field(default=15.0, ge=-50.0, le=150.0)
    temperature_delta_c: float = Field(default=3.0, ge=-15.0, le=20.0)
    planned_shutdown_transformer_ids: list[str] = Field(default_factory=list)
    capacity_override_kva: float | None = Field(default=None, gt=0)
    holiday_event_flag: bool = False
    horizon_hours: int = Field(default=24, ge=1, le=720)


# --------------------------- Direct `electricity_ml` pass-through endpoints
@router.get("/ml/feeder-forecast")
def ml_feeder_forecast(feeder_id: str | None = Query(default=None)) -> dict[str, Any]:
    return get_feeder_forecast(feeder_id=feeder_id)


@router.get("/ml/transformer-forecast")
def ml_transformer_forecast(
    transformer_id: str | None = Query(default=None),
    feeder_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_transformer_forecast(transformer_id=transformer_id, feeder_id=feeder_id)


@router.get("/ml/overload-alerts")
def ml_overload_alerts(
    risk_level: str | None = Query(default=None),
    transformer_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_overload_alerts(risk_level=risk_level, transformer_id=transformer_id)


@router.get("/ml/anomalies")
def ml_anomalies(
    asset_type: str | None = Query(default=None),
    asset_id: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    return get_anomalies(asset_type=asset_type, asset_id=asset_id, limit=limit)


@router.get("/ml/outage-risks")
def ml_outage_risks(
    risk_level: str | None = Query(default=None),
    transformer_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_outage_risks(risk_level=risk_level, transformer_id=transformer_id)


@router.get("/ml/evidence/{evidence_id}")
def ml_evidence(evidence_id: str) -> dict[str, Any]:
    try:
        return get_evidence(evidence_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/ml/model-performance")
def ml_model_performance() -> dict[str, Any]:
    return get_model_performance()


# ------------------------------------------------------------ Dataset & Assets
@router.get("/kurnool/summary")
def kurnool_summary() -> dict[str, Any]:
    counts = NetworkRiskRepository().get_dataset_counts()
    return {
        "dataset": "Kurnool Electricity Distribution Synthetic Dataset (PS03)",
        "ml_provider": "electricity_ml (provided package)",
        "date_range": "2026-06-23 to 2026-12-22 IST (183 days)",
        "scenario_f12_isolated": True,
        "counts": counts,
    }


@router.get("/kurnool/feeders")
def list_kurnool_feeders() -> list[dict[str, Any]]:
    repo = NetworkRiskRepository()
    counts = repo.get_consumer_counts_by_asset()["by_feeder"]
    feeders = repo.get_feeders()
    fc_map = {f["feeder_id"]: f for f in get_feeder_forecast().get("forecasts", [])}
    for f in feeders:
        fid = f["feeder_no"]
        f["sample_consumer_count"] = counts.get(fid, 0)
        f["next_hour_forecast"] = fc_map.get(fid)
        f["alert_count"] = len(repo.get_load_alerts(feeder_id=fid))
    return feeders


@router.get("/kurnool/transformers")
def list_kurnool_transformers(feeder_id: str | None = Query(default=None)) -> list[dict[str, Any]]:
    repo = NetworkRiskRepository()
    counts = repo.get_consumer_counts_by_asset()["by_transformer"]
    txs = repo.get_transformers(feeder_id=feeder_id)
    ovl_map = {a["asset_id"]: a for a in get_overload_alerts().get("alerts", [])}
    out_map = {a["asset_id"]: a for a in get_outage_risks().get("assessments", [])}
    for t in txs:
        tid = t["transformer_id"]
        t["sample_consumer_count"] = counts.get(tid, 0)
        t["overload_alert"] = ovl_map.get(tid)
        t["outage_risk_model5"] = out_map.get(tid)
        t["risk_level"] = ovl_map.get(tid, {}).get("risk_level", "UNKNOWN")
        t["outage_risk_level"] = out_map.get(tid, {}).get("risk_level", "UNKNOWN")
        t["alert_count"] = len(repo.get_load_alerts(transformer_id=tid))
        t["maintenance_count"] = len(repo.get_maintenance(transformer_id=tid))
    return txs


@router.get("/kurnool/consumers/search")
def search_masked_consumers(
    q: str = Query(default="", min_length=0, max_length=100),
    limit: int = Query(default=30, ge=1, le=200),
) -> list[dict[str, Any]]:
    return ComplaintFieldRepository().search_consumers_masked(query=q, limit=limit)


@router.get("/kurnool/complaints")
def list_kurnool_complaints(
    feeder_id: str | None = Query(default=None),
    transformer_id: str | None = Query(default=None),
    area: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=600),
) -> list[dict[str, Any]]:
    return ComplaintFieldRepository().get_complaints(
        feeder_id=feeder_id, transformer_id=transformer_id, area=area, limit=limit
    )


@router.post("/kurnool/complaints/cluster")
def cluster_kurnool_complaints(
    feeder_id: str | None = Query(default=None),
    limit: int = Query(default=532, ge=1, le=600),
) -> dict[str, Any]:
    rows = ComplaintFieldRepository().get_complaints(feeder_id=feeder_id, limit=limit)
    return cluster_complaints_with_evidence(rows)


@router.get("/kurnool/staff")
def list_kurnool_staff(
    feeder_id: str | None = Query(default=None),
    available_only: bool = Query(default=False),
) -> list[dict[str, Any]]:
    return ComplaintFieldRepository().get_staff(feeder_id=feeder_id, available_only=available_only)


# ------------------------------------------------------------ Horizon ML APIs
@router.post("/kurnool/forecast/feeder")
def kurnool_feeder_forecast(payload: FeederForecastReq) -> dict[str, Any]:
    repo = NetworkRiskRepository()
    meta = repo.get_feeder(payload.feeder_id) or {"feeder_no": payload.feeder_id, "rated_capacity_kva": 2500.0}
    hist = repo.get_feeder_hourly(feeder_id=payload.feeder_id, limit=240)
    return build_feeder_horizon_forecast(
        feeder_id=payload.feeder_id,
        feeder_meta=meta,
        history_rows=hist,
        horizon_hours=payload.horizon_hours,
        temperature_delta_c=payload.temperature_delta_c,
        holiday_event_flag=payload.holiday_event_flag,
    )


@router.post("/kurnool/forecast/transformer")
def kurnool_transformer_forecast(payload: TransformerForecastReq) -> dict[str, Any]:
    try:
        return get_transformer_forecast_view(
            transformer_id=payload.transformer_id,
            horizon_days=payload.horizon_days,
            temperature_delta_c=payload.temperature_delta_c,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/kurnool/anomalies/meter")
def kurnool_meter_anomalies(
    customer_id: str = Query(default="CUST-0001"),
    limit: int = Query(default=183, ge=7, le=366),
) -> dict[str, Any]:
    rows = ComplaintFieldRepository().get_consumer_meter_usage(customer_id=customer_id, limit=limit)
    return detect_consumer_meter_anomalies(rows)


# -------------------------------------------- Scoped PS03 Agents & Coordinator
@router.post("/ps03/agents/network-risk")
def run_network_risk_agent(payload: FeederForecastReq) -> dict[str, Any]:
    return DemandNetworkRiskAgent().run(
        feeder_id=payload.feeder_id,
        horizon_hours=payload.horizon_hours,
        holiday_event_flag=payload.holiday_event_flag,
        temperature_delta_c=payload.temperature_delta_c,
    )


@router.post("/ps03/agents/complaint-field")
def run_complaint_field_agent(payload: PS03CoordinateReq) -> dict[str, Any]:
    return ComplaintFieldCoordinationAgent().run(
        feeder_id=payload.feeder_id,
        transformer_id=payload.transformer_id,
        area=payload.area,
        event_id=payload.event_id,
        required_staff_level=payload.required_staff_level,
    )


@router.post("/ps03/coordinate")
def run_ps03_coordinator(payload: PS03CoordinateReq) -> dict[str, Any]:
    return PS03Coordinator().run(
        feeder_id=payload.feeder_id,
        transformer_id=payload.transformer_id,
        area=payload.area,
        event_id=payload.event_id,
        horizon_hours=payload.horizon_hours,
        holiday_event_flag=payload.holiday_event_flag,
        required_staff_level=payload.required_staff_level,
        external_rag_citations=payload.external_rag_citations,
    )


# ------------------------------------------ What-If, Scenario F-12 & 25 Evals
@router.post("/what-if")
def what_if_endpoint(payload: WhatIfReq) -> dict[str, Any]:
    try:
        return run_what_if_analysis(
            feeder_id=payload.feeder_id,
            demand_delta_pct=payload.demand_delta_pct,
            temperature_delta_c=payload.temperature_delta_c,
            planned_shutdown_transformer_ids=payload.planned_shutdown_transformer_ids,
            capacity_override_kva=payload.capacity_override_kva,
            holiday_event_flag=payload.holiday_event_flag,
            horizon_hours=payload.horizon_hours,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/scenarios/f12/analyze")
def analyze_f12_endpoint() -> dict[str, Any]:
    return analyze_scenario_f12()


@router.get("/evaluations/run")
def run_ps03_evaluations() -> dict[str, Any]:
    return run_all_25_evaluations(write_csv=True)
