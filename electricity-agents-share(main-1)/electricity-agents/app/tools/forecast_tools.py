"""Forecast tools backed exclusively by the provided `electricity_ml` package."""

from __future__ import annotations

from typing import Any

from app.ml.provider import (
    SIMULATED_DISCLAIMER,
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


class ForecastTools:
    """Thin tool wrapper around `electricity_ml.agent_tools` for agents and routes."""

    def get_feeder_forecast(self, feeder_id: str | None = None) -> dict[str, Any]:
        return get_feeder_forecast(feeder_id=feeder_id)

    def get_transformer_forecast(
        self, transformer_id: str | None = None, feeder_id: str | None = None
    ) -> dict[str, Any]:
        return get_transformer_forecast(transformer_id=transformer_id, feeder_id=feeder_id)

    def get_overload_alerts(
        self, risk_level: str | None = None, transformer_id: str | None = None
    ) -> dict[str, Any]:
        return get_overload_alerts(risk_level=risk_level, transformer_id=transformer_id)

    def get_anomalies(
        self, asset_type: str | None = None, asset_id: str | None = None, limit: int = 25
    ) -> dict[str, Any]:
        return get_anomalies(asset_type=asset_type, asset_id=asset_id, limit=limit)

    def get_outage_risks(
        self, risk_level: str | None = None, transformer_id: str | None = None
    ) -> dict[str, Any]:
        return get_outage_risks(risk_level=risk_level, transformer_id=transformer_id)

    def get_evidence(self, evidence_id: str) -> dict[str, Any]:
        return get_evidence(evidence_id)

    def get_models_status(self) -> dict[str, Any]:
        return get_official_model_statuses()

    def get_model_performance(self) -> dict[str, Any]:
        return get_model_performance()

    def get_feeder_horizon(
        self,
        feeder_id: str,
        feeder_meta: dict[str, Any],
        history_rows: list[dict[str, Any]],
        horizon_hours: int = 24,
        holiday_event_flag: bool = False,
        temperature_delta_c: float = 0.0,
    ) -> dict[str, Any]:
        return build_feeder_horizon_forecast(
            feeder_id=feeder_id,
            feeder_meta=feeder_meta,
            history_rows=history_rows,
            horizon_hours=horizon_hours,
            holiday_event_flag=holiday_event_flag,
            temperature_delta_c=temperature_delta_c,
        )

    def get_transformer_view(
        self,
        transformer_id: str,
        horizon_days: int = 1,
        temperature_delta_c: float = 0.0,
    ) -> dict[str, Any]:
        return get_transformer_forecast_view(
            transformer_id=transformer_id,
            horizon_days=horizon_days,
            temperature_delta_c=temperature_delta_c,
        )

    @staticmethod
    def disclaimer() -> str:
        return SIMULATED_DISCLAIMER
