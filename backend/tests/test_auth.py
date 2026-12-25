from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from app.auth import (
    SESSION_COOKIE_NAME,
    AuthError,
    authenticate_user,
    create_session,
    create_user,
    delete_session,
    get_user_by_session_token,
    hash_session_token,
    set_session_cookie,
    verify_password,
)
from app.db import create_db_engine, init_db
from app.main import app


def test_create_user_normalizes_validates_and_never_stores_plaintext(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    try:
        init_db(engine)
        user = create_user(engine, "  Alice_01 ", "super-secret-pw")
        assert user.username == "alice_01"
        assert user.password_hash != "super-secret-pw"
        assert "super-secret-pw" not in user.password_hash
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password("super-secret-pw", user.password_hash) is True
        assert verify_password("wrong-password", user.password_hash) is False
        assert verify_password("super-secret-pw", "not-a-valid-hash") is False

        with pytest.raises(AuthError) as exc_info:
            create_user(engine, "alice_01", "another-secret-pw")
        assert exc_info.value.code == "username_taken"

        with pytest.raises(AuthError) as exc_info:
            create_user(engine, "a!", "another-secret-pw")
        assert exc_info.value.code == "invalid_username"

        with pytest.raises(AuthError) as exc_info:
            create_user(engine, "bob", "short")
        assert exc_info.value.code == "weak_password"
    finally:
        engine.dispose()


def test_no_public_signup_endpoint_exists() -> None:
    client = TestClient(app)
    for path in ("/api/signup", "/api/register", "/api/users"):
        resp = client.post(path, json={"username": "evil", "password": "password123"})
        assert resp.status_code in (404, 405), f"unexpected public signup route: {path}"


def test_session_lifecycle_expiry_and_cookie_flags(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    try:
        init_db(engine)
        user = create_user(engine, "bob", "strong-pass-1")
        assert authenticate_user(engine, "BOB", "strong-pass-1") is not None
        assert authenticate_user(engine, "bob", "wrong") is None

        # Session token stored as SHA-256 hash, never raw token.
        raw_token, row = create_session(engine, user.id)
        assert row.id != raw_token
        assert row.id == hash_session_token(raw_token)
        found = get_user_by_session_token(engine, raw_token)
        assert found is not None and found.id == user.id

        # Expired session is rejected and cleaned up.
        expired_token, _ = create_session(engine, user.id, ttl_days=-1)
        assert get_user_by_session_token(engine, expired_token) is None

        # Delete removes active session cleanly.
        delete_session(engine, raw_token)
        assert get_user_by_session_token(engine, raw_token) is None

        # Cookie flags: HttpOnly, SameSite=Lax, Secure ONLY on HTTPS (direct or proxied).
        probe_app = FastAPI()

        @probe_app.post("/set")
        def _set(request: Request, response: Response) -> dict[str, bool]:
            set_session_cookie(response, "tok-abc", request)
            return {"ok": True}

        http_client = TestClient(probe_app, base_url="http://testserver")
        r_http = http_client.post("/set")
        sc_http = r_http.headers["set-cookie"].lower()
        assert SESSION_COOKIE_NAME in sc_http
        assert "httponly" in sc_http
        assert "samesite=lax" in sc_http
        assert "secure" not in sc_http

        r_proxied = http_client.post("/set", headers={"X-Forwarded-Proto": "https"})
        sc_proxied = r_proxied.headers["set-cookie"].lower()
        assert "httponly" in sc_proxied
        assert "samesite=lax" in sc_proxied
        assert "secure" in sc_proxied

        https_client = TestClient(probe_app, base_url="https://testserver")
        r_https = https_client.post("/set")
        assert "secure" in r_https.headers["set-cookie"].lower()
    finally:
        engine.dispose()
