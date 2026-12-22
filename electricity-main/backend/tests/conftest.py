from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database.connection import Base  # noqa: E402
from app.database import models  # noqa: F401, E402
from app.dependencies import get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def sqlite_session():
    """Disposable in-memory SQLite DB translating raw/core/demo schemas via ATTACH."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _attach_schemas(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        for schema in ("raw", "core", "demo"):
            cursor.execute(f"ATTACH DATABASE ':memory:' AS {schema}")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(sqlite_session, monkeypatch):
    monkeypatch.setenv("USE_MOCK_SERVICES", "true")
    monkeypatch.setenv("ENFORCE_INTERNAL_AUTH", "false")
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", "")
    get_settings.cache_clear()

    def _override_db():
        yield sqlite_session

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()
