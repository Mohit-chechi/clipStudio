from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import http_error
from app.auth import (
    SESSION_COOKIE_NAME,
    AuthError,
    authenticate_user,
    clear_session_cookie,
    create_session,
    delete_session,
    get_client_ip,
    get_current_user,
    hash_password,
    hash_session_token,
    login_rate_limiter,
    set_session_cookie,
    validate_password,
    verify_password,
)
from app.db import get_engine
from app.models import Session as AuthSession
from app.models import User

router = APIRouter(prefix="/api", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: str
    username: str


class AuthResponse(BaseModel):
    user: UserOut


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
) -> AuthResponse:
    norm_user = payload.username.strip().lower()
    rate_key = f"{get_client_ip(request)}:{norm_user}"

    retry_after = login_rate_limiter.retry_after_seconds(rate_key)
    if retry_after > 0:
        raise HTTPException(
            status_code=429,
            detail={
                "error": {
                    "code": "too_many_attempts",
                    "message": "Too many failed sign-in attempts. Please wait a minute and try again.",
                }
            },
            headers={"Retry-After": str(retry_after)},
        )

    user = authenticate_user(engine, payload.username, payload.password)
    if user is None:
        lockout = login_rate_limiter.record_failure(rate_key)
        if lockout > 0:
            raise HTTPException(
                status_code=429,
                detail={
                    "error": {
                        "code": "too_many_attempts",
                        "message": "Too many failed sign-in attempts. Please wait a minute and try again.",
                    }
                },
                headers={"Retry-After": str(lockout)},
            )
        raise HTTPException(
            status_code=401,
            detail={
                "error": {
                    "code": "invalid_credentials",
                    "message": "Wrong username or password.",
                }
            },
        )

    login_rate_limiter.record_success(rate_key)
    raw_token, _ = create_session(engine, user.id)
    set_session_cookie(response, raw_token, request)
    return AuthResponse(user=UserOut(id=user.id, username=user.username))


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, bool]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    delete_session(engine, raw_token)
    clear_session_cookie(response, request)
    return {"ok": True}


@router.get("/me", response_model=AuthResponse)
def me(current_user: Annotated[User, Depends(get_current_user)]) -> AuthResponse:
    return AuthResponse(user=UserOut(id=current_user.id, username=current_user.username))


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


@router.post("/password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, bool]:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise http_error(400, "wrong_password", "Current password is incorrect.")
    try:
        validate_password(payload.new_password)
    except AuthError as exc:
        raise http_error(400, exc.code, str(exc)) from exc

    keep_token_hash = hash_session_token(request.cookies.get(SESSION_COOKIE_NAME) or "")
    new_hash = hash_password(payload.new_password)
    with DBSession(engine) as db:
        db_user = db.get(User, current_user.id)
        if db_user is None:
            raise http_error(404, "not_found", "User not found.")
        db_user.password_hash = new_hash
        db.add(db_user)
        other_sessions = list(
            db.exec(
                select(AuthSession).where(
                    AuthSession.user_id == current_user.id,
                    AuthSession.id != keep_token_hash,
                )
            ).all()
        )
        for sess in other_sessions:
            db.delete(sess)
        db.commit()
    return {"ok": True}
