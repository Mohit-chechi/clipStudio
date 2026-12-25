from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import main as main_mod
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.ops import backup_database, cleanup_old_sources


def test_cleanup_old_sources_only_removes_expired_source_files(tmp_path: Path) -> None:
    videos_dir = tmp_path / "videos"
    vid_old = "a" * 32
    vid_new = "b" * 32
    old_dir = videos_dir / vid_old
    new_dir = videos_dir / vid_new
    bad_dir = videos_dir / "not-a-valid-id"
    old_dir.mkdir(parents=True)
    new_dir.mkdir(parents=True)
    bad_dir.mkdir(parents=True)

    now = time.time()
    old_source = old_dir / "source.mp4"
    old_work = old_dir / "work.mp4"
    new_source = new_dir / "source.mp4"
    bad_source = bad_dir / "source.mp4"
    for f in (old_source, old_work, new_source, bad_source):
        f.write_bytes(b"data")

    eight_days_ago = now - (8 * 86400)
    os.utime(old_source, (eight_days_ago, eight_days_ago))
    os.utime(old_work, (eight_days_ago, eight_days_ago))
    os.utime(bad_source, (eight_days_ago, eight_days_ago))

    dry = cleanup_old_sources(videos_dir, max_age_days=7, dry_run=True, now_ts=now)
    assert dry == [old_source.resolve()]
    assert old_source.exists()

    removed = cleanup_old_sources(videos_dir, max_age_days=7, dry_run=False, now_ts=now)
    assert removed == [old_source.resolve()]
    assert not old_source.exists()
    assert old_work.exists()
    assert new_source.exists()
    assert bad_source.exists()


def test_backup_database_creates_consistent_copy(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    engine = create_db_engine(db_path)
    init_db(engine)
    create_user(engine, "alice", "password-123")
    engine.dispose()

    dest = tmp_path / "backups" / "app-backup.db"
    out = backup_database(db_path, dest)
    assert out == dest and dest.exists()
    assert not (tmp_path / "backups" / "app-backup.tmp.db").exists()

    conn = sqlite3.connect(str(dest))
    try:
        rows = conn.execute("SELECT username FROM users").fetchall()
        assert rows == [("alice",)]
    finally:
        conn.close()


def test_change_password_and_spa_fallback(tmp_path: Path, monkeypatch) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "old-password-1")
    login_rate_limiter.reset()

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
    (dist / "hello.txt").write_text("asset", encoding="utf-8")
    monkeypatch.setattr(main_mod, "FRONTEND_DIST_DIR", dist)
    main_mod.app.dependency_overrides[get_engine] = lambda: engine
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        c1 = TestClient(main_mod.app)
        c2 = TestClient(main_mod.app)
        assert (
            c1.post(
                "/api/login",
                json={"username": "alice", "password": "old-password-1"},
                headers=csrf,
            ).status_code
            == 200
        )
        assert (
            c2.post(
                "/api/login",
                json={"username": "alice", "password": "old-password-1"},
                headers=csrf,
            ).status_code
            == 200
        )

        # Wrong current password rejected.
        assert (
            c1.post(
                "/api/password",
                json={"current_password": "wrong", "new_password": "new-password-2"},
                headers=csrf,
            ).status_code
            == 400
        )
        # Valid change keeps current session, revokes other session.
        ok = c1.post(
            "/api/password",
            json={"current_password": "old-password-1", "new_password": "new-password-2"},
            headers=csrf,
        )
        assert ok.status_code == 200
        assert c1.get("/api/me").status_code == 200
        assert c2.get("/api/me").status_code == 401

        # SPA fallback serves real assets & index.html, never hijacks /api/ or /data/.
        assert c1.get("/hello.txt").text == "asset"
        assert "SPA" in c1.get("/projects/123").text
        assert c1.get("/api/does-not-exist").status_code == 404
        assert c1.get("/data/videos/abc/preview.mp4").status_code == 404
    finally:
        login_rate_limiter.reset()
        main_mod.app.dependency_overrides.clear()
        engine.dispose()
