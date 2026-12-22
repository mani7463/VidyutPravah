"""Tools for inspecting grid assets, topology chains, and telemetry baselines."""

from __future__ import annotations

from typing import Any

from app.database.repository import ElectricityRepository
from app.schemas.domain_schemas import Asset, TelemetryReading


class AssetTools:
    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()

    def get_asset(self, asset_id: str) -> Asset | None:
        return self.repo.get_asset(asset_id)

    def list_assets(self, zone: str | None = None, asset_type: str | None = None) -> list[Asset]:
        return self.repo.list_assets(zone=zone, asset_type=asset_type)

    def get_upstream_chain(self, asset_id: str) -> list[Asset]:
        return self.repo.get_upstream_chain(asset_id)

    def get_child_assets(self, asset_id: str) -> list[Asset]:
        return self.repo.get_child_assets(asset_id)

    def get_recent_telemetry(self, asset_id: str, limit: int = 168) -> list[TelemetryReading]:
        return self.repo.get_telemetry(asset_id, limit=limit)

    def summarize_telemetry_baseline(self, asset: Asset, readings: list[TelemetryReading]) -> dict[str, Any]:
        """Compute current utilization, thermal metrics, and short-term load growth rate."""
        if not readings:
            return {
                "current_load_kw": 0.0,
                "current_utilization_pct": 55.0,
                "avg_utilization_pct": 55.0,
                "latest_oil_temp_c": 62.0,
                "latest_ambient_temp_c": 28.0,
                "latest_power_factor": 0.92,
                "latest_voltage_pu": 1.0,
                "load_growth_rate_pct": 0.0,
                "reading_count": 0,
            }

        latest = readings[-1]
        rated_kw = max(asset.rated_capacity_kva * max(latest.power_factor, 0.5), 1.0)
        utils = [
            (r.load_kw / max(asset.rated_capacity_kva * max(r.power_factor, 0.5), 1.0)) * 100.0
            for r in readings
        ]
        current_util = utils[-1]

        # Compare last 24h mean vs preceding 24h mean for short-term trend
        growth_rate = 0.0
        if len(readings) >= 48:
            recent_mean = sum(r.load_kw for r in readings[-24:]) / 24.0
            prev_mean = sum(r.load_kw for r in readings[-48:-24]) / 24.0
            if prev_mean > 1e-3:
                growth_rate = ((recent_mean - prev_mean) / prev_mean) * 100.0

        return {
            "current_load_kw": round(latest.load_kw, 2),
            "rated_kw": round(rated_kw, 2),
            "current_utilization_pct": round(current_util, 2),
            "avg_utilization_pct": round(sum(utils) / len(utils), 2),
            "max_utilization_pct": round(max(utils), 2),
            "latest_oil_temp_c": round(latest.temperature_c, 2),
            "latest_ambient_temp_c": round(latest.ambient_temp_c, 2),
            "latest_power_factor": round(latest.power_factor, 4),
            "latest_voltage_pu": round(latest.voltage_pu, 4),
            "latest_phase_imbalance_pct": round(latest.phase_imbalance_pct, 2),
            "latest_frequency_hz": round(latest.frequency_hz, 3),
            "load_growth_rate_pct": round(growth_rate, 2),
            "reading_count": len(readings),
            "latest_timestamp": latest.timestamp,
        }
