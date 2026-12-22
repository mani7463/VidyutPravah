"""Configuration settings for the Electricity Distribution RAG service.

All secrets and tunable parameters are loaded from environment variables or .env.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DOCUMENTS_DIR = PROJECT_ROOT / "documents"

DOCUMENT_TIERS: List[str] = ["approved", "demo"]

DOCUMENT_CATEGORIES: List[str] = [
    "network_mapping",
    "operating_limits",
    "maintenance",
    "fault_outage",
    "escalation",
    "communication",
    "field_verification",
]

AGENT_CATEGORY_PROFILES: Dict[str, List[str]] = {
    "demand_risk_agent": [
        "operating_limits",
        "maintenance",
        "escalation",
        "network_mapping",
        "fault_outage",
    ],
    "complaint_agent": [
        "fault_outage",
        "field_verification",
        "communication",
        "escalation",
        "maintenance",
        "operating_limits",
    ],
    "coordinator_agent": list(DOCUMENT_CATEGORIES),
}

ALLOWED_AGENTS: List[str] = list(AGENT_CATEGORY_PROFILES.keys())


class RAGSettings(BaseSettings):
    """Environment-driven settings for electricity-rag."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # OpenAI LLM settings for grounded answer generation
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")

    # Embedding model configuration
    embedding_provider: str = Field(
        default="sentence_transformers", alias="EMBEDDING_PROVIDER"
    )
    embedding_model: str = Field(
        default="intfloat/multilingual-e5-small", alias="EMBEDDING_MODEL"
    )
    embedding_dimension: int = Field(default=384, alias="EMBEDDING_DIMENSION")

    # Storage backend: 'pgvector' (production) or 'memory' (opt-in local Swagger dev mode)
    rag_storage_backend: str = Field(default="pgvector", alias="RAG_STORAGE_BACKEND")

    # PostgreSQL + pgvector settings (isolated schema)
    database_url: str = Field(
        default="postgresql+psycopg://rag_user:rag_password@localhost:5432/smart_grid_rag",
        alias="DATABASE_URL",
    )
    rag_db_schema: str = Field(default="rag", alias="RAG_DB_SCHEMA")

    # Retrieval settings
    rag_top_k: int = Field(default=5, ge=1, le=20, alias="RAG_TOP_K")
    rag_similarity_threshold: float = Field(
        default=0.55, ge=0.0, le=1.0, alias="RAG_SIMILARITY_THRESHOLD"
    )
    rag_enable_reranker: bool = Field(default=True, alias="RAG_ENABLE_RERANKER")
    rag_candidate_multiplier: int = Field(
        default=3, ge=1, le=10, alias="RAG_CANDIDATE_MULTIPLIER"
    )

    # Chunking settings
    rag_chunk_size: int = Field(default=800, ge=200, le=4000, alias="RAG_CHUNK_SIZE")
    rag_chunk_overlap: int = Field(
        default=120, ge=0, le=1000, alias="RAG_CHUNK_OVERLAP"
    )
    rag_chunk_max_tokens: int = Field(
        default=450, ge=64, le=2048, alias="RAG_CHUNK_MAX_TOKENS"
    )

    # OCR fallback settings for scanned PDF pages
    rag_enable_ocr_fallback: bool = Field(
        default=True, alias="RAG_ENABLE_OCR_FALLBACK"
    )
    rag_ocr_min_chars: int = Field(default=30, ge=0, le=500, alias="RAG_OCR_MIN_CHARS")
    rag_ocr_dpi: int = Field(default=200, ge=100, le=400, alias="RAG_OCR_DPI")
    rag_ocr_lang: str = Field(default="eng+tel", alias="RAG_OCR_LANG")

    # Approval guard defaults
    rag_allow_demo_documents: bool = Field(
        default=True, alias="RAG_ALLOW_DEMO_DOCUMENTS"
    )
    rag_allow_unverified_documents: bool = Field(
        default=False, alias="RAG_ALLOW_UNVERIFIED_DOCUMENTS"
    )

    # Documents & API server
    rag_documents_dir: Path = Field(
        default=DEFAULT_DOCUMENTS_DIR, alias="RAG_DOCUMENTS_DIR"
    )
    rag_api_port: int = Field(default=8001, ge=1, le=65535, alias="RAG_API_PORT")

    @field_validator("embedding_provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"sentence_transformers", "openai", "local_tfidf"}:
            raise ValueError(
                "EMBEDDING_PROVIDER must be 'sentence_transformers', 'openai', or 'local_tfidf'"
            )
        return normalized

    @field_validator("rag_storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"pgvector", "memory"}:
            raise ValueError("RAG_STORAGE_BACKEND must be 'pgvector' or 'memory'")
        return normalized

    @field_validator("rag_chunk_overlap")
    @classmethod
    def validate_overlap(cls, value: int, info) -> int:
        chunk_size = info.data.get("rag_chunk_size", 800)
        if value >= chunk_size:
            raise ValueError("RAG_CHUNK_OVERLAP must be smaller than RAG_CHUNK_SIZE")
        return value

    @field_validator("rag_documents_dir", mode="before")
    @classmethod
    def resolve_documents_dir(cls, value):
        if value is None or value == "":
            return DEFAULT_DOCUMENTS_DIR
        path = Path(value)
        if not path.is_absolute():
            return PROJECT_ROOT / path
        return path


@lru_cache(maxsize=1)
def get_settings() -> RAGSettings:
    """Return cached RAGSettings instance."""
    return RAGSettings()
