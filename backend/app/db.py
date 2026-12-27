from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, event
from sqlmodel import Session as DBSession
from sqlmodel import SQLModel, create_engine

import app.models  # noqa: F401  # Register all SQLModel tables before metadata.create_all
from app.config import DATA_DIR

DB_PATH = DATA_DIR / "app.db"
BUSY_TIMEOUT_MS = 5000


def _apply_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS};")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
    finally:
        cursor.close()


def create_db_engine(db_path: Path = DB_PATH) -> Engine:
    """Create a SQLite engine configured with WAL mode, 5s busy timeout, and foreign keys."""
    resolved = db_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{resolved.as_posix()}",
        connect_args={
            "timeout": BUSY_TIMEOUT_MS / 1000.0,
            "check_same_thread": False,
        },
    )
    event.listen(engine, "connect", _apply_sqlite_pragmas)
    return engine


_default_engine: Engine | None = None


def get_engine() -> Engine:
    global _default_engine
    if _default_engine is None:
        _default_engine = create_db_engine(DB_PATH)
    return _default_engine


def init_db(engine: Engine | None = None) -> Engine:
    """Ensure all database tables exist on `engine` (defaults to `data/app.db`)."""
    target = engine or get_engine()
    SQLModel.metadata.create_all(target)
    _add_missing_columns(target)
    return target


# create_all() never changes an existing table, so new columns are listed here.
_NEW_COLUMNS = (
    ("users", "brand_color", "VARCHAR(16) NOT NULL DEFAULT ''"),
    ("users", "brand_logo_path", "VARCHAR"),
    ("users", "custom_words", "VARCHAR(1000) NOT NULL DEFAULT ''"),
    ("videos", "language", "VARCHAR(8) NOT NULL DEFAULT 'en'"),
    ("videos", "mode", "VARCHAR(16) NOT NULL DEFAULT 'long'"),
    ("videos", "focus", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("videos", "video_type", "VARCHAR(16) NOT NULL DEFAULT 'auto'"),
    ("videos", "range_start", "REAL"),
    ("videos", "range_end", "REAL"),
    ("jobs", "post_id", "VARCHAR"),
    ("clips", "color_look", "VARCHAR(16) NOT NULL DEFAULT 'none'"),
    ("clips", "progress_bar", "BOOLEAN NOT NULL DEFAULT 0"),
    ("clips", "punch_in", "BOOLEAN NOT NULL DEFAULT 0"),
    ("clips", "tighten", "BOOLEAN NOT NULL DEFAULT 0"),
    ("clips", "sfx", "VARCHAR(64) NOT NULL DEFAULT 'none'"),
    ("clips", "music", "VARCHAR(64) NOT NULL DEFAULT 'none'"),
    ("clips", "even_loudness", "BOOLEAN NOT NULL DEFAULT 1"),
    ("clips", "denoise", "BOOLEAN NOT NULL DEFAULT 0"),
    ("clips", "highlight_important", "BOOLEAN NOT NULL DEFAULT 0"),
    ("clips", "highlight_words", "TEXT NOT NULL DEFAULT '[]'"),
    ("clips", "is_manual", "BOOLEAN NOT NULL DEFAULT 0"),
    ("saved_looks", "even_loudness", "BOOLEAN NOT NULL DEFAULT 1"),
    ("saved_looks", "denoise", "BOOLEAN NOT NULL DEFAULT 0"),
)


def _add_missing_columns(engine: Engine) -> None:
    with engine.begin() as conn:
        for table, column, ddl in _NEW_COLUMNS:
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def get_db_session(engine: Engine | None = None) -> Iterator[DBSession]:
    """Yield a short-lived SQLModel session."""
    target = engine or get_engine()
    with DBSession(target) as session:
        yield session
