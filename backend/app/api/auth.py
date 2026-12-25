from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import Engine

from app.auth import (
    SESSION_COOKIE_NAME,
    authenticate_user,
    clear_session_cookie,
    create_session,
    delete_session,
    get_client_ip,
    get_current_user,
    login_rate_limiter,
    set_session_cookie,
)
from app.db import get_engine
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
