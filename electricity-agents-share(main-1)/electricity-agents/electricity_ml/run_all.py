"""End-to-end training & intelligence pipeline for all 5 Kurnool ML modules.

Usage (VS Code / terminal):
    python run_all.py

Usage (Google Colab):
    %run run_all.py

Outputs:
    - models/*.joblib and models/model_metadata.json
    - outputs/predictions/*
    - outputs/alerts/*
    - outputs/evidence_reports/*
    - outputs/graphs/*.png
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from src import PROTOTYPE_DISCLAIMER, __version__
from src.anomaly_detection import run_anomaly_detection
from src.data_preprocessing import get_project_paths, to_json_safe
from src.evidence_engine import EvidenceRegistry
from src.feeder_forecasting import run_feeder_forecasting
from src.outage_intelligence import run_outage_intelligence
from src.overload_intelligence import run_overload_intelligence
from src.transformer_forecasting import run_transformer_forecasting

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("run_all")


def run_pipeline() -> dict:
    paths = get_project_paths()
    logger.info("=" * 72)
    logger.info("Kurnool Electricity Distribution Intelligence System v%s", __version__)
    logger.info(PROTOTYPE_DISCLAIMER)
    logger.info("=" * 72)

    # 1. Build traceable evidence registry from actual CSV tables
    logger.info("Step 0/5: Building Evidence Registry from CSV source tables...")
    registry = EvidenceRegistry.build_from_datasets()
    ev_path = registry.save()
    logger.info("Evidence Registry indexed %d source records -> %s", len(registry), ev_path)

    # 2. Model 1: Feeder Demand Forecasting
    logger.info("Step 1/5: Training & evaluating Model 1 (Feeder Demand Forecasting)...")
    m1 = run_feeder_forecasting()

    # 3. Model 2: Transformer Peak Demand Forecasting
    logger.info("Step 2/5: Training & evaluating Model 2 (Transformer Peak Demand Forecasting)...")
    m2 = run_transformer_forecasting()

    # 4. Model 3: Overload Intelligence
    logger.info("Step 3/5: Running Model 3 (Evidence-Based Overload Intelligence)...")
    m3 = run_overload_intelligence()

    # 5. Model 4: Anomaly Detection
    logger.info("Step 4/5: Training & running Model 4 (Isolation Forest Anomaly Detection)...")
    m4 = run_anomaly_detection()
    added_ev = registry.register_anomaly_sources(
        m4["artifacts"]["feeder_anomalies_json"],
        m4["artifacts"]["transformer_anomalies_json"],
    )
    registry.save(ev_path)
    logger.info("Indexed %d additional historical telemetry records cited by anomalies (total=%d)", added_ev, len(registry))

    # 6. Model 5: Outage Risk Intelligence
    logger.info("Step 5/5: Running Model 5 (Outage Risk Audit & Qualitative Assessment)...")
    m5 = run_outage_intelligence()

    metadata = to_json_safe(
        {
            "project": "Kurnool Electricity Distribution Intelligence System",
            "system_version": __version__,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "disclaimer": PROTOTYPE_DISCLAIMER,
            "data_cutoff_ist": "2026-12-22T23:00:00+05:30",
            "excluded_fixtures": ["Scenario_F12.csv", "Scenario_F12_Assets.csv", "Scenario_F12_Complaints.csv", "Scenario_F12_Evidence.csv"],
            "legacy_non_conflated_tables": ["Transformer_Load_Daily.csv"],
            "evidence_registry": {
                "path": str(ev_path),
                "total_indexed_records": len(registry),
            },
            "models": {
                "model_1_feeder_demand_forecasting": m1,
                "model_2_transformer_demand_forecasting": m2,
                "model_3_overload_intelligence": m3,
                "model_4_anomaly_detection": m4,
                "model_5_outage_risk_intelligence": m5,
            },
        }
    )

    meta_path = paths["models"] / "model_metadata.json"
    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(metadata, fh, indent=2)
    logger.info("Saved consolidated metadata -> %s", meta_path)
    return metadata


if __name__ == "__main__":
    run_pipeline()
