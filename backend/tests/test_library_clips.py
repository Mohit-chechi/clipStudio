from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_list_all_clips_returns_only_owned_clips_with_project_title(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    alice_user = create_user(engine, "alice", "alice-pass-1")
    bob_user = create_user(engine, "bob", "bob-pass-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        v_alice = Video(
            user_id=alice_user.id,
            source_type="upload",
            title="Alice Podcast",
            duration=120.0,
            status="ready",
            rights_confirmed=True,
        )
        v_bob = Video(
            user_id=bob_user.id,
            source_type="upload",
            title="Bob Talk",
            duration=120.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add_all([v_alice, v_bob])
        db.flush()
        db.add_all(
            [
                Clip(video_id=v_alice.id, start=0.0, end=30.0, headline="Alice One", score=70.0),
                Clip(
                    video_id=v_alice.id,
                    start=30.0,
                    end=60.0,
                    headline="Alice Best",
                    score=91.0,
                    decision="approved",
                ),
                Clip(video_id=v_bob.id, start=0.0, end=30.0, headline="Bob Secret", score=99.0),
            ]
        )
        db.commit()

    app.dependency_overrides[get_engine] = lambda: engine
    try:
        anon = TestClient(app)
        assert anon.get("/api/clips").status_code == 401

        alice = _login("alice", "alice-pass-1")
        bob = _login("bob", "bob-pass-2")

        alice_clips = alice.get("/api/clips").json()["clips"]
        assert [c["headline"] for c in alice_clips] == ["Alice Best", "Alice One"]
        assert all(c["project_title"] == "Alice Podcast" for c in alice_clips)

        bob_clips = bob.get("/api/clips").json()["clips"]
        assert [c["headline"] for c in bob_clips] == ["Bob Secret"]
        assert bob_clips[0]["project_title"] == "Bob Talk"
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
