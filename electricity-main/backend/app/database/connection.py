from typing import Dict, Any, Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base metadata for Main-owned schemas (raw, core, demo)."""


def _build_connect_args(database_url: str, sslmode: str) -> Dict[str, Any]:
    connect_args: Dict[str, Any] = {}
    if database_url.startswith("postgresql") and sslmode:
        connect_args["sslmode"] = sslmode
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return connect_args


settings = get_settings()

_engine_kwargs: Dict[str, Any] = {
    "echo": settings.db_echo,
    "pool_pre_ping": True,
    "future": True,
    "connect_args": _build_connect_args(settings.database_url, settings.db_sslmode),
}

if not settings.database_url.startswith("sqlite"):
    _engine_kwargs["pool_size"] = settings.db_pool_size
    _engine_kwargs["max_overflow"] = settings.db_max_overflow

engine = create_engine(settings.database_url, **_engine_kwargs)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def get_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_db_connection() -> Dict[str, Any]:
    """Quick readiness check for /health; never throws raw credentials."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"connected": True, "dialect": engine.dialect.name}
    except Exception as exc:  # pragma: no cover - runtime connectivity check
        return {
            "connected": False,
            "dialect": engine.dialect.name,
            "error": type(exc).__name__,
        }
