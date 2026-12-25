from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from app.auth import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    AuthError,
    LoginRateLimiter,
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
    headers = {CSRF_HEADER_NAME: "1"}
    for path in ("/api/signup", "/api/register", "/api/users"):
        resp = client.post(
            path,
            json={"username": "evil", "password": "password123"},
            headers=headers,
        )
        assert resp.status_code in (404, 405), f"unexpected public signup route: {path}"


def test_csrf_header_required_on_mutating_api_requests() -> None:
    client = TestClient(app)
    # GET requests do not need the custom header.
    assert client.get("/api/health").status_code == 200

    # Any mutating /api/ call without X-ClipStudio-Request is blocked with 403.
    for method in ("post", "put", "patch", "delete"):
        resp = getattr(client, method)("/api/anything")
        assert resp.status_code == 403
        body = resp.json()
        assert body["error"]["code"] == "csrf_header_missing"

    # With the header, middleware lets it proceed (404/405 for unknown route).
    resp_ok = client.post("/api/anything", headers={CSRF_HEADER_NAME: "1"})
    assert resp_ok.status_code != 403


def test_login_rate_limiter_blocks_for_one_minute_after_5_failures() -> None:
    now = [100.0]
    limiter = LoginRateLimiter(clock=lambda: now[0])
    key = "127.0.0.1:alice"

    for attempt in range(1, 5):
        assert limiter.record_failure(key) == 0, f"should not block on attempt {attempt}"
        assert limiter.is_blocked(key) is False

    # 5th failure triggers a 60-second lockout.
    assert limiter.record_failure(key) == 60
    assert limiter.is_blocked(key) is True
    assert limiter.retry_after_seconds(key) == 60

    # After 59 seconds, still blocked; after 60 seconds, unblocked cleanly.
    now[0] += 59.0
    assert limiter.is_blocked(key) is True
    assert limiter.retry_after_seconds(key) == 1
    now[0] += 1.0
    assert limiter.is_blocked(key) is False

    # Successful login clears earlier failures.
    limiter.record_failure(key)
    limiter.record_failure(key)
    limiter.record_success(key)
    for _ in range(4):
        assert limiter.record_failure(key) == 0
    assert limiter.is_blocked(key) is False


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
