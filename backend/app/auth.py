from __future__ import annotations

import re
from collections.abc import Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.models import User

USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")
MIN_PASSWORD_LEN = 8
_PASSWORD_HASHER = PasswordHasher()


class AuthError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_username(raw_username: str) -> str:
    cleaned = raw_username.strip().lower()
    if not USERNAME_RE.match(cleaned):
        raise AuthError(
            "invalid_username",
            "Username must be 3 to 32 characters using letters, numbers, '.', '_', or '-'.",
        )
    return cleaned


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise AuthError(
            "weak_password",
            f"Password must be at least {MIN_PASSWORD_LEN} characters long.",
        )


def hash_password(password: str) -> str:
    """Hash a password with Argon2id via `argon2-cffi`."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    if not stored_hash:
        return False
    try:
        return _PASSWORD_HASHER.verify(stored_hash, password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def create_user(
    engine: Engine,
    raw_username: str,
    password: str,
    *,
    hasher: Callable[[str], str] = hash_password,
) -> User:
    """Create a private user account (CLI-only; there is no public sign-up)."""
    username = validate_username(raw_username)
    validate_password(password)
    pw_hash = hasher(password)

    with DBSession(engine) as db:
        existing = db.exec(select(User).where(User.username == username)).first()
        if existing is not None:
            raise AuthError(
                "username_taken",
                f"User '{username}' already exists.",
            )
        user = User(username=username, password_hash=pw_hash)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
