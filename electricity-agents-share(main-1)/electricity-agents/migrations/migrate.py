"""Idempotent SQL migration runner."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.database.connection import get_db

logger = logging.getLogger(__name__)


def run_migrations(migrations_dir: Path | None = None, db_path: str | None = None) -> list[str]:
    """Apply all unapplied *.sql migration files in lexical order."""
    settings = get_settings()
    target_dir = migrations_dir or settings.migrations_path
    if not target_dir.exists():
        raise FileNotFoundError(f"Migrations directory not found: {target_dir}")

    sql_files = sorted(target_dir.glob("*.sql"))
    applied: list[str] = []

    with get_db(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        existing = {
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }

        for sql_file in sql_files:
            version = sql_file.stem
            if version in existing:
                continue
            script = sql_file.read_text(encoding="utf-8")
            conn.executescript(script)
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, now),
            )
            applied.append(version)
            logger.info("Applied migration %s", version)

    return applied


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = run_migrations()
    print(f"Applied migrations: {result or 'none (already up to date)'}")
