from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for the Main application service (:8000).

    - Main owns PostgreSQL schemas: raw, core, demo (never ai or rag).
    - Frontend (:5173) talks ONLY to Main (/api/v1).
    - Agents (:8001) and RAG (:8002) are independent REST services.
    """

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "VidyutPravah Main API"
    app_version: str = "2.0.0"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    internal_prefix: str = "/internal/v1"
    log_level: str = "INFO"

    # Shared PostgreSQL + pgvector (port 5436 local Docker or Supabase TLS)
    database_url: str = (
        "postgresql+psycopg://vidyut_main:change_me_local_dev@localhost:5436/vidyutpravah"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False
    db_sslmode: str = ""

    # Independent services (server-side only; never exposed to React)
    agent_api_url: str = "http://localhost:8001"
    rag_api_url: str = "http://localhost:8002"
    use_mock_services: bool = False
    http_timeout_seconds: float = 30.0

    # JWT & demo auth configuration (passwords are hashed with scrypt before storing in DB)
    jwt_secret_key: str = "vidyutpravah-local-dev-jwt-secret-change-in-prod-2026"
    jwt_expires_seconds: int = 86400
    default_consumer_password: str = "consumer123"
    default_employee_password: str = "employee123"
    default_admin_password: str = "admin123"
    admin_login_id: str = "ADM-001"

    # Scoped service-to-service authentication tokens
    internal_service_token: str = ""
    agent_service_token: str = ""
    rag_service_token: str = ""
    enforce_internal_auth: bool = False

    # CORS for React frontend (Vite :5173) — comma-separated string avoids pydantic-settings JSON parse error
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Seed & domain configuration (Master Spec pp.9 & 15)
    seed_version: str = "kurnool-correct-datasets-v1"
    display_timezone: str = "Asia/Kolkata"
    assumed_power_factor: float = 0.92
    risk_medium_threshold_pct: float = 70.0
    risk_high_threshold_pct: float = 90.0
    risk_threshold_source: str = "synthetic_seed_mock_config_70_90"

    # Repository paths
    data_dir: Path = REPO_ROOT / "data"
    contracts_dir: Path = REPO_ROOT / "contracts"
    correct_datasets_dir: Path = REPO_ROOT.parent / "correct datasets"

    # Safety bounds for internal read endpoints
    internal_max_limit: int = 200

    @property
    def cors_origin_list(self) -> List[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def raw_data_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_data_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def mock_fixtures_dir(self) -> Path:
        return self.contracts_dir / "mock_fixtures"


@lru_cache
def get_settings() -> Settings:
    return Settings()
