from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.api import youtube as youtube_api
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import YouTubeAccount
from app.providers.youtube import (
    YOUTUBE_SCOPES,
    TokenBundle,
    YouTubeError,
    decrypt_token,
    encrypt_token,
    oauth_state_store,
)


class _FakeOAuthClient:
    def exchange_code(self, **_kw) -> TokenBundle:
        return TokenBundle(
            access_token="access-secret-123",
            refresh_token="refresh-secret-456",
            expires_at="2027-01-01T00:00:00+00:00",
        )

    def fetch_channel_name(self, access_token: str) -> str:
        assert access_token == "access-secret-123"
        return "Alice Studio"


def _login(username: str, password: str) -> TestClient:
    c = TestClient(app)
    r = c.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert r.status_code == 200
    return c


def test_token_encryption_roundtrip_and_wrong_key() -> None:
    enc = encrypt_token("my-refresh-token", "key-one")
    assert enc != "my-refresh-token"
    assert "my-refresh-token" not in enc
    assert decrypt_token(enc, "key-one") == "my-refresh-token"
    try:
        decrypt_token(enc, "wrong-key")
        raise AssertionError("expected YouTubeError on wrong key")
    except YouTubeError as exc:
        assert exc.code == "reconnect_required"


def test_youtube_oauth_connect_state_encrypt_account_and_disconnect(
    tmp_path: Path,
    monkeypatch,
) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    alice_user = create_user(engine, "alice", "password-1")
    create_user(engine, "bob", "password-2")
    login_rate_limiter.reset()
    oauth_state_store.clear()

    monkeypatch.setattr(youtube_api.settings, "google_client_id", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(youtube_api.settings, "google_client_secret", "csecret")
    monkeypatch.setattr(youtube_api.settings, "token_key", "super-secret-token-key")

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[youtube_api.get_youtube_oauth_client] = _FakeOAuthClient
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        alice = _login("alice", "password-1")
        bob = _login("bob", "password-2")

        assert alice.get("/api/youtube/account").json()["connected"] is False

        # Connect returns offline OAuth URL with both required scopes and CSRF state.
        conn = alice.get("/api/youtube/connect")
        assert conn.status_code == 200
        auth_url = conn.json()["auth_url"]
        state = conn.json()["state"]
        qs = parse_qs(urlparse(auth_url).query)
        assert qs["access_type"] == ["offline"]
        assert qs["prompt"] == ["consent"]
        assert set(qs["scope"][0].split()) == set(YOUTUBE_SCOPES)

        # Bob cannot hijack Alice's OAuth state.
        assert bob.get(f"/api/youtube/callback?code=abc&state={state}").status_code == 400
        # State was consumed on bad attempt so replay also fails!
        assert alice.get(f"/api/youtube/callback?code=abc&state={state}").status_code == 400

        # User cancelling on Google redirects smoothly back to Settings.
        cancelled = alice.get(
            "/api/youtube/callback?error=access_denied", follow_redirects=False
        )
        assert cancelled.status_code == 302
        assert cancelled.headers["location"] == "/settings?youtube=cancelled"

        # Fresh state -> callback succeeds, stores ENCRYPTED tokens, never leaks them.
        state2 = alice.get("/api/youtube/connect").json()["state"]
        cb = alice.get(
            f"/api/youtube/callback?code=abc&state={state2}", follow_redirects=False
        )
        assert cb.status_code == 302
        assert cb.headers["location"] == "/settings?youtube=connected"
        assert "access-secret-123" not in cb.text
        assert "refresh-secret-456" not in cb.text

        # Confirm DB holds encrypted values, not plaintext tokens.
        with DBSession(engine) as db:
            acct = db.get(YouTubeAccount, alice_user.id)
            assert acct is not None
            assert "access-secret-123" not in acct.encrypted_access_token
            assert "refresh-secret-456" not in acct.encrypted_refresh_token
            assert (
                decrypt_token(acct.encrypted_refresh_token, "super-secret-token-key")
                == "refresh-secret-456"
            )

        # Account status shows channel name, no tokens; Bob still sees disconnected.
        st_a = alice.get("/api/youtube/account")
        assert st_a.status_code == 200
        assert st_a.json()["connected"] is True
        assert st_a.json()["channel_name"] == "Alice Studio"
        assert "refresh" not in st_a.text and "access" not in st_a.text
        assert bob.get("/api/youtube/account").json()["connected"] is False

        # Disconnect requires CSRF header and deletes only Alice's account.
        assert alice.delete("/api/youtube/account").status_code == 403
        assert alice.delete("/api/youtube/account", headers=csrf).status_code == 200
        assert alice.get("/api/youtube/account").json()["connected"] is False
    finally:
        oauth_state_store.clear()
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
