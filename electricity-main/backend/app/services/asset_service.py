from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.config import Settings
from app.database.connection import check_db_connection
from app.database.repositories import AssetRepository


class AssetService:
    def __init__(self, db: Optional[Session], settings: Settings):
        self.db = db
        self.settings = settings
        self.repo = AssetRepository(db) if db is not None else None

    def get_dashboard_summary(self) -> Dict[str, Any]:
        warnings: List[str] = []
        db_status = check_db_connection()
        counts = {
            "substations": 0,
            "feeders": 0,
            "transformers": 0,
            "consumers": 0,
            "complaints": 0,
            "outages": 0,
            "alerts": 0,
            "maintenance": 0,
        }
        data_status = "empty_awaiting_seed"

        if db_status.get("connected") and self.repo is not None:
            try:
                counts = self.repo.count_summary()
                data_status = "seeded" if counts["feeders"] > 0 else "empty_awaiting_seed"
                if counts["feeders"] == 0:
                    warnings.append(
                        "Database connected, but core tables are empty. Place the 35 CSVs in data/raw/ and run scripts/seed.py."
                    )
            except Exception as exc:
                data_status = "schema_not_migrated"
                warnings.append(
                    f"Database connected, but core schema tables are unavailable ({type(exc).__name__}). Run migrations first."
                )
        else:
            data_status = "database_offline"
            warnings.append(
                "PostgreSQL database is not reachable; dashboard is showing scaffold defaults."
            )

        if self.settings.use_mock_services:
            warnings.append("Agent and RAG clients are running in mock fixture mode.")

        return {
            "seed_version": self.settings.seed_version,
            "database_connected": bool(db_status.get("connected")),
            "data_status": data_status,
            "counts": counts,
            "risk_bands": {
                "LOW": f"< {self.settings.risk_medium_threshold_pct}%",
                "MEDIUM": f"{self.settings.risk_medium_threshold_pct}% to < {self.settings.risk_high_threshold_pct}%",
                "HIGH": f">= {self.settings.risk_high_threshold_pct}%",
                "source": self.settings.risk_threshold_source,
            },
            "assumed_power_factor": self.settings.assumed_power_factor,
            "warnings": warnings,
        }

    def list_assets(
        self,
        asset_type: Optional[str] = None,
        area: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        if self.repo is None:
            return []
        return self.repo.list_assets(asset_type=asset_type, area=area, limit=limit)

    def get_asset(self, asset_id: str) -> Optional[Dict[str, Any]]:
        if self.repo is None:
            return None
        return self.repo.get_asset_by_id(asset_id)
