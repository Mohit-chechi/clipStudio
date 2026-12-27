from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session as DBSession

from app.db import BUSY_TIMEOUT_MS, create_db_engine, init_db
from app.models import Clip, Job, Post, SavedLook, Upload, User, Video, YouTubeAccount
from app.models import Session as AuthSession

EXPECTED_TABLES = {
    "users",
    "sessions",
    "uploads",
    "videos",
    "jobs",
    "clips",
    "youtube_accounts",
    "posts",
    "saved_looks",
}


def test_init_db_creates_all_tables_and_enables_wal_timeout_fks(tmp_path: Path) -> None:
    db_file = tmp_path / "app.db"
    engine = create_db_engine(db_file)
    try:
        init_db(engine)
        table_names = set(inspect(engine).get_table_names())
        assert table_names == EXPECTED_TABLES

        with engine.connect() as conn:
            journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar_one()
            busy_timeout = conn.execute(text("PRAGMA busy_timeout;")).scalar_one()
            foreign_keys = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()

        assert str(journal_mode).lower() == "wal"
        assert int(busy_timeout) == BUSY_TIMEOUT_MS
        assert int(foreign_keys) == 1
    finally:
        engine.dispose()


def test_foreign_keys_enforce_integrity_and_cascade_delete(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    try:
        init_db(engine)

        # Inserting a Video for a missing user must fail when foreign_keys=ON.
        with DBSession(engine) as db:
            db.add(
                Video(
                    user_id="nonexistent",
                    source_type="upload",
                    title="Orphan video",
                    rights_confirmed=True,
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

        # Insert full hierarchy across all 8 tables, then verify user delete cascades.
        with DBSession(engine) as db:
            user = User(username="alice", password_hash="hashed")
            db.add(user)
            db.flush()

            db.add(AuthSession(id="tok123", user_id=user.id, expires_at="2030-01-01T00:00:00+00:00"))
            db.add(Upload(user_id=user.id, file_name="demo.mp4", size=1024))
            video = Video(user_id=user.id, source_type="upload", title="Demo", rights_confirmed=True)
            db.add(video)
            db.flush()

            clip = Clip(video_id=video.id, start=0.0, end=35.0, headline="Great hook")
            db.add(clip)
            db.flush()

            db.add(Job(video_id=video.id, clip_id=clip.id, type="render_clip"))
            db.add(YouTubeAccount(user_id=user.id, channel_name="Alice Channel"))
            db.add(Post(clip_id=clip.id, user_id=user.id, title="Short #1"))
            db.add(SavedLook(user_id=user.id, name="Warm Look"))
            db.commit()
            user_id = user.id

        with DBSession(engine) as db:
            owner = db.get(User, user_id)
            assert owner is not None
            db.delete(owner)
            db.commit()

        with engine.connect() as conn:
            for table in EXPECTED_TABLES:
                count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
                assert int(count) == 0, f"expected {table} to be empty after cascade delete"
    finally:
        engine.dispose()
