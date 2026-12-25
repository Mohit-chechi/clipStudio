from __future__ import annotations

import hashlib
import math
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.db import get_engine
from app.models import Session as AuthSession
from app.models import User

USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,32}$")
MIN_PASSWORD_LEN = 8
SESSION_COOKIE_NAME = "clipstudio_session"
SESSION_TTL_DAYS = 14
CSRF_HEADER_NAME = "X-ClipStudio-Request"
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 60.0
_PASSWORD_HASHER = PasswordHasher()


@dataclass
class _FailureState:
    count: int = 0
    locked_until: float = 0.0


class LoginRateLimiter:
    """Blocks login for `lockout_seconds` after `max_failures` consecutive bad tries."""

    def __init__(
        self,
        *,
        max_failures: int = LOGIN_MAX_FAILURES,
        lockout_seconds: float = LOGIN_LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_failures = max_failures
        self._lockout_seconds = lockout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._states: dict[str, _FailureState] = {}

    def retry_after_seconds(self, key: str) -> int:
        now = self._clock()
        with self._lock:
            state = self._states.get(key)
            if state is None:
                return 0
            if state.locked_until > now:
                return max(1, math.ceil(state.locked_until - now))
            if state.locked_until > 0.0:
                self._states.pop(key, None)
            return 0

    def is_blocked(self, key: str) -> bool:
        return self.retry_after_seconds(key) > 0

    def record_failure(self, key: str) -> int:
        """Record a failed attempt; return lockout seconds if now blocked, else 0."""
        now = self._clock()
        with self._lock:
            state = self._states.get(key)
            if state is None or (0.0 < state.locked_until <= now):
                state = _FailureState()
                self._states[key] = state
            state.count += 1
            if state.count >= self._max_failures:
                state.locked_until = now + self._lockout_seconds
                return max(1, math.ceil(self._lockout_seconds))
            return 0

    def record_success(self, key: str) -> None:
        with self._lock:
            self._states.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._states.clear()


login_rate_limiter = LoginRateLimiter()


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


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


def authenticate_user(engine: Engine, raw_username: str, password: str) -> User | None:
    """Verify credentials and return the User, or None if invalid."""
    username = raw_username.strip().lower()
    if not username or not password:
        return None
    with DBSession(engine) as db:
        user = db.exec(select(User).where(User.username == username)).first()
        if user is None or not verify_password(password, user.password_hash):
            return None
        return user


def hash_session_token(raw_token: str) -> str:
    """Store only the SHA-256 hash of session tokens in SQLite."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_https_request(request: Request) -> bool:
    """Return True when the request arrived over HTTPS directly or via Tailscale proxy."""
    if request.url.scheme.lower() == "https":
        return True
    forwarded = request.headers.get("x-forwarded-proto", "")
    return forwarded.split(",")[0].strip().lower() == "https"


def create_session(
    engine: Engine,
    user_id: str,
    *,
    ttl_days: int = SESSION_TTL_DAYS,
) -> tuple[str, AuthSession]:
    """Create a random session token and store its SHA-256 hash in `sessions`."""
    raw_token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(UTC) + timedelta(days=ttl_days)).isoformat()
    row = AuthSession(
        id=hash_session_token(raw_token),
        user_id=user_id,
        expires_at=expires_at,
    )
    with DBSession(engine) as db:
        db.add(row)
        db.commit()
        db.refresh(row)
    return raw_token, row


def get_user_by_session_token(engine: Engine, raw_token: str | None) -> User | None:
    """Look up a non-expired session token and return its owning User."""
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    with DBSession(engine) as db:
        row = db.get(AuthSession, token_hash)
        if row is None:
            return None
        try:
            expires_at = datetime.fromisoformat(row.expires_at)
        except ValueError:
            db.delete(row)
            db.commit()
            return None
        if expires_at <= datetime.now(UTC):
            db.delete(row)
            db.commit()
            return None
        return db.get(User, row.user_id)


def delete_session(engine: Engine, raw_token: str | None) -> None:
    if not raw_token:
        return
    token_hash = hash_session_token(raw_token)
    with DBSession(engine) as db:
        row = db.get(AuthSession, token_hash)
        if row is not None:
            db.delete(row)
            db.commit()


def set_session_cookie(
    response: Response,
    raw_token: str,
    request: Request,
    *,
    max_age: int = SESSION_TTL_DAYS * 86400,
) -> None:
    """Attach the session token as an HttpOnly, SameSite=Lax cookie (Secure on HTTPS)."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        path="/",
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        path="/",
    )


def get_current_user(
    request: Request,
    engine: Annotated[Engine, Depends(get_engine)],
) -> User:
    """FastAPI dependency returning the signed-in User or raising 401."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    user = get_user_by_session_token(engine, raw_token)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "error": {
                    "code": "unauthorized",
                    "message": "Please sign in to continue.",
                }
            },
        )
    return user
