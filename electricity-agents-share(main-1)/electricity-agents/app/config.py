"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Central runtime configuration for the electricity-agents backend."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Service metadata
    app_name: str = "Electricity Grid Multi-Agent Service"
    app_version: str = "1.0.0"
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"

    # Frontend CORS
    cors_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    # Storage & startup behavior
    database_url: str = "sqlite:///./electricity_agents.db"
    seed_on_startup: bool = True
    auto_train_models: bool = True

    # Project directories
    models_dir: str = "./models"
    fixtures_dir: str = "./fixtures"
    migrations_dir: str = "./migrations"

    # Optional external backend integration (Main FastAPI service)
    main_backend_url: str = ""
    main_backend_api_key: str = ""
    main_backend_timeout_seconds: float = 10.0

    # Optional external RAG FastAPI service (no vector DB bundled in this repo)
    rag_service_url: str = ""
    rag_service_api_key: str = ""
    rag_service_timeout_seconds: float = 8.0

    # Optional LLM synthesis (supports Qwen 2.5 via Ollama, OpenAI, Gemini, Anthropic)
    llm_provider: Literal["none", "ollama", "openai", "gemini", "anthropic"] = "none"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 20.0

    # ML and safety guard thresholds (MOCK demonstration thresholds, NOT official utility limits)
    forecast_horizon_default_hours: int = 24
    forecast_horizon_max_hours: int = 720
    overload_medium_threshold_pct: float = 70.0
    overload_high_threshold_pct: float = 90.0
    anomaly_score_threshold: float = 0.60
    approval_risk_threshold: float = 0.75
    dispatch_confidence_threshold: float = 0.65
    peak_utilization_threshold: float = 85.0

    def resolve_path(self, raw_path: str) -> Path:
        """Resolve a configured relative path against the repository root."""
        path = Path(raw_path)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @property
    def models_path(self) -> Path:
        return self.resolve_path(self.models_dir)

    @property
    def fixtures_path(self) -> Path:
        return self.resolve_path(self.fixtures_dir)

    @property
    def migrations_path(self) -> Path:
        return self.resolve_path(self.migrations_dir)

    @property
    def sqlite_path(self) -> str:
        """Extract the SQLite filesystem path (or ':memory:') from database_url."""
        url = self.database_url.strip()
        if url in {":memory:", "sqlite:///:memory:", "sqlite://"}:
            return ":memory:"
        if url.startswith("sqlite:///"):
            raw = url[len("sqlite:///"):]
            path = Path(raw)
            return str(path if path.is_absolute() else (PROJECT_ROOT / path).resolve())
        if url.startswith("sqlite://"):
            raw = url[len("sqlite://"):]
            return raw
        return str(self.resolve_path(url))

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
