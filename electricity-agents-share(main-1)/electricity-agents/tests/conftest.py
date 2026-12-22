"""Shared pytest fixtures providing isolated SQLite DB seeded with Kurnool + demo fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT, get_settings
from app.database.kurnool_loader import load_kurnool_dataset
from app.database.repository import ElectricityRepository
from app.database.seed import seed_database
from migrations.migrate import run_migrations


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_electricity.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("MAIN_BACKEND_URL", "")
    monkeypatch.setenv("SEED_ON_STARTUP", "true")
    get_settings.cache_clear()

    run_migrations(db_path=str(db_file))
    repo = ElectricityRepository(db_path=str(db_file))
    seed_database(repo=repo, force=True)
    if (PROJECT_ROOT / "data" / "kurnool" / "Feeder_Load_Hourly.csv").exists():
        load_kurnool_dataset(db_path=str(db_file), force=True)

    yield {"db_path": str(db_file), "repo": repo}
    get_settings.cache_clear()


@pytest.fixture()
def client(test_env):
    from app.main import create_app

    with TestClient(create_app()) as tc:
        yield tc
