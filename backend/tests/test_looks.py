from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api.looks import MAX_LOOKS_PER_USER
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_saved_looks_crud_validation_and_user_isolation(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "alice-pass-1")
    create_user(engine, "bob", "bob-pass-2")
    login_rate_limiter.reset()
    app.dependency_overrides[get_engine] = lambda: engine
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = _login("alice", "alice-pass-1")
        bob = _login("bob", "bob-pass-2")

        assert alice.get("/api/looks").json() == {"looks": []}

        # Reject blank names and unsafe audio paths.
        bad_name = alice.post("/api/looks", json={"name": "   "}, headers=csrf)
        assert bad_name.status_code == 400
        assert bad_name.json()["error"]["code"] == "invalid_name"

        bad_sfx = alice.post(
            "/api/looks",
            json={"name": "Bad", "sfx": "../evil.wav"},
            headers=csrf,
        )
        assert bad_sfx.status_code == 400
        assert bad_sfx.json()["error"]["code"] == "invalid_audio"

        created = alice.post(
            "/api/looks",
            json={
                "name": "Warm Punchy",
                "style": "neon_lime",
                "caption_position": "middle",
                "color_look": "warm",
                "progress_bar": True,
                "punch_in": True,
                "tighten": False,
                "sfx": "none",
                "music": "none",
            },
            headers=csrf,
        )
        assert created.status_code == 201
        look = created.json()["look"]
        assert look["name"] == "Warm Punchy"
        assert look["style"] == "neon_lime"
        assert look["caption_position"] == "middle"
        assert look["color_look"] == "warm"
        assert look["progress_bar"] is True
        assert look["punch_in"] is True
        assert look["tighten"] is False

        # Bob cannot see or delete Alice's saved look.
        assert bob.get("/api/looks").json() == {"looks": []}
        assert bob.delete(f"/api/looks/{look['id']}", headers=csrf).status_code == 404

        assert len(alice.get("/api/looks").json()["looks"]) == 1

        # Alice can delete her own saved look.
        deleted = alice.delete(f"/api/looks/{look['id']}", headers=csrf)
        assert deleted.status_code == 200
        assert alice.get("/api/looks").json() == {"looks": []}

        # Enforce per-user cap.
        for i in range(MAX_LOOKS_PER_USER):
            r = alice.post("/api/looks", json={"name": f"Look {i}"}, headers=csrf)
            assert r.status_code == 201
        over = alice.post("/api/looks", json={"name": "One Too Many"}, headers=csrf)
        assert over.status_code == 400
        assert over.json()["error"]["code"] == "too_many_looks"
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
