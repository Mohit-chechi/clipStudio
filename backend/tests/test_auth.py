from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import AuthError, create_user, verify_password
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
