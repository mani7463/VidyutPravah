"""PostgreSQL + pgvector connection and initialization management."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)


class RAGBase(DeclarativeBase):
    """Isolated SQLAlchemy declarative base strictly for RAG tables."""


_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def get_engine(database_url: Optional[str] = None) -> Engine:
    """Create or return the cached SQLAlchemy engine."""
    global _engine, _session_factory

    if database_url is not None:
        return create_engine(database_url, pool_pre_ping=True, future=True)

    if _engine is None:
        settings = get_settings()
        _engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
        _session_factory = sessionmaker(
            bind=_engine, autocommit=False, autoflush=False, expire_on_commit=False
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the cached session factory."""
    global _session_factory
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory


@contextmanager
def get_db_session(engine: Optional[Engine] = None) -> Iterator[Session]:
    """Context-managed database session with automatic rollback on error."""
    if engine is not None:
        factory = sessionmaker(
            bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
        )
    else:
        factory = get_session_factory()

    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_vector_db(engine: Optional[Engine] = None) -> None:
    """Ensure pgvector extension, isolated schema, tables, and HNSW index exist."""
    from app.database import models  # noqa: F401

    settings = get_settings()
    target_engine = engine or get_engine()
    schema_name = settings.rag_db_schema

    if target_engine.dialect.name != "postgresql":
        RAGBase.metadata.create_all(bind=target_engine)
        return

    with target_engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))

    RAGBase.metadata.create_all(bind=target_engine)

    index_name = f"ix_{schema_name}_chunks_embedding_hnsw"
    table_ref = f'"{schema_name}".document_chunks'
    try:
        with target_engine.begin() as conn:
            conn.execute(
                text(
                    f"""
                    CREATE INDEX IF NOT EXISTS {index_name}
                    ON {table_ref}
                    USING hnsw (embedding vector_cosine_ops)
                    """
                )
            )
    except Exception as exc:
        logger.warning("Could not create HNSW index: %s", exc)


def check_db_connection(engine: Optional[Engine] = None) -> bool:
    """Verify PostgreSQL connectivity and pgvector extension presence."""
    target_engine = engine or get_engine()
    with target_engine.connect() as conn:
        conn.execute(text("SELECT 1"))
        if target_engine.dialect.name == "postgresql":
            result = conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            ).fetchone()
            return result is not None
    return True
