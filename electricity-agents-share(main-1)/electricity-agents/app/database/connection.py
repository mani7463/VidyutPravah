"""Thread-safe SQLite connection manager."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import get_settings

_lock = threading.Lock()
_memory_conn: sqlite3.Connection | None = None


def _configure_connection(conn: sqlite3.Connection) -> sqlite3.Connection:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection."""
    target = db_path or get_settings().sqlite_path
    if target == ":memory:":
        global _memory_conn
        with _lock:
            if _memory_conn is None:
                _memory_conn = _configure_connection(
                    sqlite3.connect(":memory:", check_same_thread=False)
                )
            return _memory_conn

    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    _configure_connection(conn)
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_db(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection, committing on success."""
    target = db_path or get_settings().sqlite_path
    conn = get_connection(target)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if target != ":memory:":
            conn.close()


def check_db_health(db_path: str | None = None) -> bool:
    """Return True if the database is reachable and responsive."""
    try:
        with get_db(db_path) as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except Exception:
        return False


def reset_memory_db() -> None:
    """Reset the shared in-memory connection (used in tests)."""
    global _memory_conn
    with _lock:
        if _memory_conn is not None:
            _memory_conn.close()
            _memory_conn = None
