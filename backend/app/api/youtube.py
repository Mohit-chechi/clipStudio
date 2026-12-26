from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy import Engine
from sqlmodel import Session as DBSession

from app.api.deps import http_error
from app.auth import get_current_user
from app.config import SettingsError, settings
from app.db import get_engine
from app.models import User, YouTubeAccount
from app.providers.youtube import (
    DEFAULT_REDIRECT_URI,
    YouTubeError,
    YouTubeOAuthClient,
    build_auth_url,
    encrypt_token,
    oauth_state_store,
)

router = APIRouter(prefix="/api/youtube", tags=["youtube"])


def get_youtube_oauth_client() -> YouTubeOAuthClient:
    return YouTubeOAuthClient()


def _require_youtube_settings() -> tuple[str, str, str]:
    try:
        settings.require_for("youtube_oauth")
    except SettingsError as exc:
        raise http_error(400, "youtube_not_configured", str(exc)) from exc
    return (
        settings.google_client_id.strip(),
        settings.google_client_secret.strip(),
        settings.token_key.strip(),
    )


@router.get("/connect")
def connect_youtube(
    current_user: Annotated[User, Depends(get_current_user)],
    redirect: bool = False,
) -> Any:
    client_id, _client_secret, _token_key = _require_youtube_settings()
    state = oauth_state_store.issue(current_user.id)
    auth_url = build_auth_url(
        client_id=client_id,
        redirect_uri=DEFAULT_REDIRECT_URI,
        state=state,
    )
    if redirect:
        return RedirectResponse(url=auth_url, status_code=302)
    return {"auth_url": auth_url, "state": state}


@router.get("/callback")
def youtube_callback(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    oauth_client: Annotated[YouTubeOAuthClient, Depends(get_youtube_oauth_client)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error:
        raise http_error(
            400,
            "youtube_denied",
            "YouTube connection was cancelled.",
        )
    if not state or not oauth_state_store.consume(state, current_user.id):
        raise http_error(
            400,
            "invalid_state",
            "This YouTube sign-in link expired or did not match your session. Try again.",
        )
    if not code:
        raise http_error(400, "missing_code", "Google did not return an authorization code.")

    client_id, client_secret, token_key = _require_youtube_settings()
    try:
        tokens = oauth_client.exchange_code(
            code=code,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=DEFAULT_REDIRECT_URI,
        )
        channel_name = oauth_client.fetch_channel_name(tokens.access_token)
        enc_access = encrypt_token(tokens.access_token, token_key)
        enc_refresh = encrypt_token(tokens.refresh_token, token_key)
    except YouTubeError as exc:
        raise http_error(400, exc.code, str(exc)) from exc

    with DBSession(engine) as db:
        account = db.get(YouTubeAccount, current_user.id)
        if account is None:
            account = YouTubeAccount(
                user_id=current_user.id,
                channel_name=channel_name,
                encrypted_access_token=enc_access,
                encrypted_refresh_token=enc_refresh,
                token_expires_at=tokens.expires_at,
            )
        else:
            account.channel_name = channel_name
            account.encrypted_access_token = enc_access
            if enc_refresh:
                account.encrypted_refresh_token = enc_refresh
            account.token_expires_at = tokens.expires_at
        db.add(account)
        db.commit()

    return RedirectResponse(url="/settings?youtube=connected", status_code=302)


@router.get("/account")
def get_youtube_account(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        account = db.get(YouTubeAccount, current_user.id)
    if account is None:
        return {
            "connected": False,
            "channel_name": None,
            "token_expires_at": None,
            "needs_reconnect": False,
        }
    return {
        "connected": True,
        "channel_name": account.channel_name,
        "token_expires_at": account.token_expires_at,
        "needs_reconnect": not bool(account.encrypted_refresh_token),
    }


@router.delete("/account")
def disconnect_youtube_account(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, bool]:
    with DBSession(engine) as db:
        account = db.get(YouTubeAccount, current_user.id)
        if account is not None:
            db.delete(account)
            db.commit()
    return {"ok": True}
