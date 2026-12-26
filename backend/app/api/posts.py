from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.clips import get_owned_clip
from app.api.deps import http_error, not_found
from app.api.videos import _serialize_job
from app.api.youtube import get_youtube_oauth_client
from app.auth import get_current_user
from app.config import SettingsError
from app.db import get_engine
from app.models import Clip, Job, Post, User, YouTubeAccount
from app.providers.youtube import YouTubeError, YouTubeOAuthClient
from app.worker import _ensure_valid_access_token

router = APIRouter(prefix="/api/posts", tags=["posts"])

MIN_SCHEDULE_LEAD_MINUTES = 15


class CreatePostRequest(BaseModel):
    clip_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    made_for_kids: bool = False
    publish_at: str | None = None


class PatchPostRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    made_for_kids: bool | None = None
    publish_at: str | None = None
    status: Literal["draft", "cancelled"] | None = None


def _serialize_post(post: Post) -> dict[str, Any]:
    return {
        "id": post.id,
        "clip_id": post.clip_id,
        "user_id": post.user_id,
        "title": post.title,
        "description": post.description,
        "made_for_kids": post.made_for_kids,
        "publish_at": post.publish_at,
        "status": post.status,
        "youtube_id": post.youtube_id,
        "error": post.error,
    }


def _parse_and_validate_publish_at(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise http_error(
            400,
            "invalid_publish_time",
            "Publish time must be a valid date and time.",
        ) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    utc_dt = dt.astimezone(UTC)
    earliest = datetime.now(UTC) + timedelta(minutes=MIN_SCHEDULE_LEAD_MINUTES)
    if utc_dt < earliest:
        raise http_error(
            400,
            "publish_time_too_soon",
            "Choose a publish time at least 15 minutes from now.",
        )
    return utc_dt.isoformat()


@router.post("", status_code=201)
def create_post(
    payload: CreatePostRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    clip, _video = get_owned_clip(engine, payload.clip_id, current_user.id)
    publish_at = _parse_and_validate_publish_at(payload.publish_at)
    post = Post(
        clip_id=clip.id,
        user_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description,
        made_for_kids=payload.made_for_kids,
        publish_at=publish_at,
        status="draft",
    )
    with DBSession(engine) as db:
        db.add(post)
        db.commit()
        db.refresh(post)
        return {"post": _serialize_post(post)}


@router.get("")
def list_posts(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        rows = list(
            db.exec(
                select(Post)
                .where(Post.user_id == current_user.id)
                .order_by(Post.publish_at.asc(), Post.id.asc())  # type: ignore[union-attr]
            ).all()
        )
    return {"posts": [_serialize_post(p) for p in rows]}


@router.patch("/{post_id}")
def patch_post(
    post_id: str,
    payload: PatchPostRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    yt_client: Annotated[YouTubeOAuthClient, Depends(get_youtube_oauth_client)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        post = db.exec(
            select(Post).where(Post.id == post_id, Post.user_id == current_user.id)
        ).first()
        if post is None:
            raise not_found("Scheduled post was not found.")
        if post.status == "posted":
            raise http_error(400, "already_posted", "Posted videos cannot be changed here.")

        new_title = post.title if payload.title is None else payload.title.strip()
        new_desc = post.description if payload.description is None else payload.description
        new_kids = post.made_for_kids if payload.made_for_kids is None else payload.made_for_kids
        new_publish_at = (
            post.publish_at
            if payload.publish_at is None
            else _parse_and_validate_publish_at(payload.publish_at)
        )
        new_status = post.status if payload.status is None else payload.status
        youtube_id = post.youtube_id
        acct = db.get(YouTubeAccount, current_user.id) if youtube_id else None
        acct_data = (
            (
                acct.user_id,
                acct.token_expires_at,
                acct.encrypted_access_token,
                acct.encrypted_refresh_token,
            )
            if acct is not None
            else None
        )

    if youtube_id:
        if acct_data is None:
            raise http_error(400, "reconnect_required", "Reconnect YouTube")
        # Cancelling omits publishAt so YouTube leaves the video private.
        yt_publish_at = None if new_status == "cancelled" else new_publish_at
        try:
            access_token = _ensure_valid_access_token(
                engine,
                user_id=acct_data[0],
                token_expires_at=acct_data[1],
                encrypted_access_token=acct_data[2],
                encrypted_refresh_token=acct_data[3],
                yt_client=yt_client,
            )
            yt_client.update_scheduled_video(
                access_token=access_token,
                youtube_id=youtube_id,
                title=new_title,
                description=new_desc,
                made_for_kids=new_kids,
                publish_at_utc=yt_publish_at,
            )
        except (YouTubeError, SettingsError) as exc:
            msg = (
                "Reconnect YouTube"
                if isinstance(exc, YouTubeError) and exc.code == "invalid_grant"
                else str(exc)
            )
            raise http_error(400, "youtube_update_failed", msg) from exc

    with DBSession(engine) as db:
        post = db.exec(
            select(Post).where(Post.id == post_id, Post.user_id == current_user.id)
        ).first()
        if post is None:
            raise not_found("Scheduled post was not found.")
        post.title = new_title
        post.description = new_desc
        post.made_for_kids = new_kids
        post.publish_at = None if new_status == "cancelled" else new_publish_at
        post.status = new_status
        post.error = None
        db.add(post)
        db.commit()
        db.refresh(post)
        return {"post": _serialize_post(post)}


@router.post("/{post_id}/publish", status_code=202)
def queue_post_publish(
    post_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        post = db.exec(
            select(Post).where(Post.id == post_id, Post.user_id == current_user.id)
        ).first()
        if post is None:
            raise not_found("Scheduled post was not found.")
        if post.youtube_id:
            raise http_error(
                400,
                "already_uploaded",
                "This post has already been uploaded to YouTube.",
            )
        if post.status == "cancelled":
            raise http_error(400, "post_cancelled", "This post was cancelled. Create a new one.")
        clip = db.get(Clip, post.clip_id)
        if clip is None or not clip.file_path:
            raise http_error(400, "clip_not_ready", "Render this clip before scheduling.")
        waiting = db.exec(
            select(Job).where(Job.post_id == post.id, Job.status.in_(("queued", "running")))  # type: ignore[attr-defined]
        ).first()
        if waiting is not None:
            return {"job": _serialize_job(waiting)}
        job = Job(
            post_id=post.id,
            video_id=clip.video_id,
            clip_id=clip.id,
            type="publish_post",
            stage="upload",
            status="queued",
            progress=0,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return {"job": _serialize_job(job)}


@router.delete("/{post_id}")
def delete_post(
    post_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, bool]:
    with DBSession(engine) as db:
        post = db.exec(
            select(Post).where(Post.id == post_id, Post.user_id == current_user.id)
        ).first()
        if post is None:
            raise not_found("Scheduled post was not found.")
        if post.status == "uploading":
            raise http_error(400, "upload_in_progress", "Wait for the upload to finish first.")
        db.delete(post)
        db.commit()
    return {"ok": True}
