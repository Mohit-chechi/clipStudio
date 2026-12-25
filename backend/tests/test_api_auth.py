from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app


def test_login_me_logout_and_lockout_flow(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "secret-pass-1")
    login_rate_limiter.reset()
    app.dependency_overrides[get_engine] = lambda: engine
    try:
        client = TestClient(app)
        csrf = {CSRF_HEADER_NAME: "1"}

        # Signed out -> /api/me returns 401 in exact error shape.
        r_me0 = client.get("/api/me")
        assert r_me0.status_code == 401
        assert r_me0.json()["error"]["code"] == "unauthorized"

        # 4 wrong tries -> 401; 5th wrong try -> 429 lockout for 60s.
        for _ in range(4):
            bad = client.post(
                "/api/login",
                json={"username": "alice", "password": "wrong"},
                headers=csrf,
            )
            assert bad.status_code == 401
            assert bad.json()["error"]["code"] == "invalid_credentials"

        fifth = client.post(
            "/api/login",
            json={"username": "alice", "password": "wrong"},
            headers=csrf,
        )
        assert fifth.status_code == 429
        assert fifth.json()["error"]["code"] == "too_many_attempts"
        assert "Retry-After" in fifth.headers

        # Even correct password is blocked while locked out.
        blocked = client.post(
            "/api/login",
            json={"username": "alice", "password": "secret-pass-1"},
            headers=csrf,
        )
        assert blocked.status_code == 429

        # After lockout resets, login succeeds, cookie works on /api/me, no password_hash leaked.
        login_rate_limiter.reset()
        r_login = client.post(
            "/api/login",
            json={"username": "ALICE", "password": "secret-pass-1"},
            headers=csrf,
        )
        assert r_login.status_code == 200
        assert r_login.json()["user"]["username"] == "alice"
        assert "password_hash" not in r_login.text
        sc = r_login.headers["set-cookie"].lower()
        assert "httponly" in sc and "samesite=lax" in sc

        r_me = client.get("/api/me")
        assert r_me.status_code == 200
        assert r_me.json()["user"]["username"] == "alice"

        # Logout requires CSRF header, clears session, and /api/me returns 401 again.
        assert client.post("/api/logout").status_code == 403
        r_out = client.post("/api/logout", headers=csrf)
        assert r_out.status_code == 200
        assert client.get("/api/me").status_code == 401
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
