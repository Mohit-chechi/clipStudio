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
from app.auth import get_current_user
from app.db import get_engine
from app.models import Post, User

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
) -> dict[str, Any]:
    with DBSession(engine) as db:
        post = db.exec(
            select(Post).where(Post.id == post_id, Post.user_id == current_user.id)
        ).first()
        if post is None:
            raise not_found("Scheduled post was not found.")
        if post.status == "posted":
            raise http_error(400, "already_posted", "Posted videos cannot be changed here.")

        if payload.title is not None:
            post.title = payload.title.strip()
        if payload.description is not None:
            post.description = payload.description
        if payload.made_for_kids is not None:
            post.made_for_kids = payload.made_for_kids
        if payload.publish_at is not None:
            post.publish_at = _parse_and_validate_publish_at(payload.publish_at)
        if payload.status is not None:
            post.status = payload.status

        db.add(post)
        db.commit()
        db.refresh(post)
        return {"post": _serialize_post(post)}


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
