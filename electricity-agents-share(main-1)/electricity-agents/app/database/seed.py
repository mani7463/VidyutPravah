"""Idempotent fixture loader that seeds SQLite with realistic grid data."""

from __future__ import annotations

import json
import logging
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings
from app.database.repository import ElectricityRepository
from app.schemas.domain_schemas import Asset, Complaint, Crew, Outage, TelemetryReading

logger = logging.getLogger(__name__)


def generate_default_telemetry(assets: list[Asset], days: int = 10, seed: int = 42) -> list[TelemetryReading]:
    """Generate deterministic hourly telemetry including realistic anomalies for stressed assets."""
    rng = random.Random(seed)
    end_dt = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
    hours = days * 24
    start_dt = end_dt - timedelta(hours=hours - 1)
    readings: list[TelemetryReading] = []

    for asset in assets:
        # Higher baseline utilization on select assets so agents surface rich findings
        base_util = {
            "SUB-NORTH-01": 0.72,
            "FDR-NORTH-02": 0.84,
            "TX-NORTH-201": 0.91,
            "SUB-IND-01": 0.76,
            "TX-IND-101": 0.87,
        }.get(asset.asset_id, 0.56)

        for i in range(hours):
            ts = start_dt + timedelta(hours=i)
            hour = ts.hour
            is_weekend = ts.weekday() >= 5

            # Dual-peak residential/mixed curve vs flatter industrial curve
            if asset.zone == "Industrial":
                diurnal = 0.85 + 0.18 * math.sin((hour - 6) * math.pi / 12)
                if is_weekend:
                    diurnal *= 0.82
            else:
                morning = 0.18 * math.exp(-((hour - 9) ** 2) / 10.0)
                evening = 0.30 * math.exp(-((hour - 19) ** 2) / 12.0)
                diurnal = 0.74 + morning + evening
                if is_weekend:
                    diurnal *= 0.91

            ambient_temp = 26.0 + 7.5 * math.sin((hour - 9) * math.pi / 12) + rng.gauss(0, 1.0)
            humidity = max(25.0, min(92.0, 58.0 - 12.0 * math.sin((hour - 9) * math.pi / 12) + rng.gauss(0, 3.0)))
            temp_factor = 1.0 + max(0.0, (ambient_temp - 24.0)) * 0.015

            util = max(0.18, min(1.08, base_util * diurnal * temp_factor + rng.gauss(0, 0.025)))
            power_factor = max(0.76, min(0.99, 0.94 - (0.04 if asset.zone == "Industrial" else 0.0) + rng.gauss(0, 0.012)))
            voltage_pu = max(0.84, min(1.10, 1.0 - max(0.0, util - 0.75) * 0.14 + rng.gauss(0, 0.008)))
            oil_temp = ambient_temp + 18.0 + (util ** 1.7) * 44.0 + asset.age_years * 0.35 + rng.gauss(0, 1.4)
            freq_hz = 50.0 + rng.gauss(0, 0.04)
            imbalance = max(0.4, 1.3 + max(0.0, util - 0.80) * 8.0 + rng.gauss(0, 0.35))

            # Inject clear anomalies in the most recent 18 hours on two stressed assets
            if asset.asset_id == "TX-NORTH-201" and i >= hours - 6:
                util = min(1.18, util + 0.19)
                voltage_pu = 0.865 + rng.gauss(0, 0.006)
                oil_temp = 104.0 + rng.gauss(0, 2.0)
                power_factor = 0.81 + rng.gauss(0, 0.01)
                imbalance = 9.2 + rng.gauss(0, 0.6)
                freq_hz = 49.45 + rng.gauss(0, 0.05)
            elif asset.asset_id == "FDR-NORTH-02" and hours - 10 <= i <= hours - 7:
                voltage_pu = 0.885 + rng.gauss(0, 0.008)
                imbalance = 7.4 + rng.gauss(0, 0.5)
                oil_temp += 18.0
            elif asset.asset_id == "TX-IND-101" and i >= hours - 3:
                util = min(1.12, util + 0.14)
                power_factor = 0.78 + rng.gauss(0, 0.01)
                oil_temp = 96.0 + rng.gauss(0, 1.8)

            load_kw = round(asset.rated_capacity_kva * util * power_factor, 2)
            current_amps = round((load_kw * 1000.0) / (math.sqrt(3) * asset.voltage_kv * 1000.0 * max(power_factor, 0.5)), 2)

            readings.append(
                TelemetryReading(
                    asset_id=asset.asset_id,
                    timestamp=ts.isoformat(),
                    load_kw=load_kw,
                    voltage_pu=round(voltage_pu, 4),
                    current_amps=current_amps,
                    power_factor=round(power_factor, 4),
                    temperature_c=round(oil_temp, 2),
                    ambient_temp_c=round(ambient_temp, 2),
                    humidity_pct=round(humidity, 1),
                    frequency_hz=round(freq_hz, 3),
                    phase_imbalance_pct=round(imbalance, 2),
                )
            )
    return readings


def seed_database(
    repo: ElectricityRepository | None = None,
    fixtures_dir: Path | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Seed SQLite tables from JSON fixture files if empty (or when force=True)."""
    settings = get_settings()
    repository = repo or ElectricityRepository()
    base = fixtures_dir or settings.fixtures_path

    if not force and repository.count_rows("assets") > 0:
        logger.info("Database already seeded; skipping fixture load.")
        return {"skipped": 1}

    assets_raw = json.loads((base / "assets.json").read_text(encoding="utf-8"))
    assets = [Asset(**item) for item in assets_raw]
    for asset in assets:
        repository.upsert_asset(asset)

    staff_raw = json.loads((base / "staff.json").read_text(encoding="utf-8"))
    for item in staff_raw:
        repository.upsert_crew(Crew(**item))

    complaints_raw = json.loads((base / "complaints.json").read_text(encoding="utf-8"))
    for item in complaints_raw:
        repository.upsert_complaint(Complaint(**item))

    outages_raw = json.loads((base / "outages.json").read_text(encoding="utf-8"))
    for item in outages_raw:
        repository.upsert_outage(Outage(**item))

    telemetry_file = base / "telemetry_history.json"
    if telemetry_file.exists():
        raw_t = json.loads(telemetry_file.read_text(encoding="utf-8"))
        telemetry = [TelemetryReading(**row) for row in raw_t]
    else:
        telemetry = generate_default_telemetry(assets, days=10)
    repository.insert_telemetry_batch(telemetry)

    counts = {
        "assets": len(assets),
        "crews": len(staff_raw),
        "complaints": len(complaints_raw),
        "outages": len(outages_raw),
        "telemetry_readings": len(telemetry),
    }
    logger.info("Seeded database: %s", counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from migrations.migrate import run_migrations

    run_migrations()
    print(seed_database(force=True))
