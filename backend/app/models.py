from __future__ import annotations

import secrets
from datetime import UTC, datetime

from sqlmodel import Field, SQLModel


def utc_now_iso() -> str:
    """Return the current UTC timestamp in compact ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    """Return a cryptographically random 32-char lowercase hex identifier."""
    return secrets.token_hex(16)


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: str = Field(default_factory=new_id, primary_key=True)
    username: str = Field(unique=True, index=True, max_length=64)
    password_hash: str
    brand_color: str = Field(default="", max_length=16)
    brand_logo_path: str | None = Field(default=None)
    custom_words: str = Field(default="", max_length=1000)


class Session(SQLModel, table=True):
    __tablename__ = "sessions"

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    expires_at: str = Field(index=True)


class Upload(SQLModel, table=True):
    __tablename__ = "uploads"

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    file_name: str = Field(max_length=255)
    size: int = Field(ge=0)
    received_chunks: str = Field(default="[]")  # JSON list of chunk indices
    created_at: str = Field(default_factory=utc_now_iso)


class Video(SQLModel, table=True):
    __tablename__ = "videos"

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    source_type: str = Field(max_length=16)  # "upload" | "youtube"
    source_url: str | None = Field(default=None)
    title: str = Field(default="Untitled video", max_length=300)
    duration: float | None = Field(default=None)
    status: str = Field(default="waiting", index=True, max_length=32)
    clip_count: int = Field(default=5, ge=2, le=10)
    length_choice: str = Field(default="medium", max_length=16)
    style: str = Field(default="bold_pop", max_length=32)
    language: str = Field(default="en", max_length=8)  # en | hi | auto
    mode: str = Field(default="long", max_length=16)  # long | short
    focus: str = Field(default="", max_length=200)
    video_type: str = Field(default="auto", max_length=16)
    range_start: float | None = Field(default=None)
    range_end: float | None = Field(default=None)
    rights_confirmed: bool = Field(default=False)
    created_at: str = Field(default_factory=utc_now_iso, index=True)


class Clip(SQLModel, table=True):
    __tablename__ = "clips"

    id: str = Field(default_factory=new_id, primary_key=True)
    video_id: str = Field(foreign_key="videos.id", ondelete="CASCADE", index=True)
    start: float
    end: float
    headline: str = Field(default="", max_length=120)
    reason: str = Field(default="")
    description: str = Field(default="")
    hashtags: str = Field(default="[]")  # JSON list of 3 hashtags
    hook: int = Field(default=0, ge=0, le=100)
    pacing: float = Field(default=0.0, ge=0.0, le=100.0)
    engagement: int = Field(default=0, ge=0, le=100)
    score: float = Field(default=0.0, ge=0.0, le=100.0, index=True)
    style: str = Field(default="bold_pop", max_length=32)
    caption_position: str = Field(default="lower", max_length=16)
    caption_edits: str = Field(default="{}")  # JSON map of word index -> edited text
    crop_mode: str = Field(default="auto", max_length=16)
    crop_x: float = Field(default=0.5, ge=0.0, le=1.0)
    color_look: str = Field(default="none", max_length=16)  # none | bright | warm | mono
    progress_bar: bool = Field(default=False)
    punch_in: bool = Field(default=False)
    tighten: bool = Field(default=False)
    sfx: str = Field(default="none", max_length=64)
    music: str = Field(default="none", max_length=64)
    even_loudness: bool = Field(default=True)
    denoise: bool = Field(default=False)
    highlight_important: bool = Field(default=False)
    highlight_words: str = Field(default="[]")
    is_manual: bool = Field(default=False)
    thumb_choice: str = Field(default="frame_1.jpg", max_length=64)
    thumb_text: str = Field(default="{}")  # JSON object for headline lines/colors/pos
    decision: str = Field(default="pending", max_length=16)  # pending|approved|rejected
    version: int = Field(default=1, ge=1)
    file_path: str | None = Field(default=None)
    thumb_path: str | None = Field(default=None)
    srt_path: str | None = Field(default=None)


class Job(SQLModel, table=True):
    __tablename__ = "jobs"

    id: str = Field(default_factory=new_id, primary_key=True)
    video_id: str = Field(foreign_key="videos.id", ondelete="CASCADE", index=True)
    clip_id: str | None = Field(
        default=None,
        foreign_key="clips.id",
        ondelete="CASCADE",
        index=True,
    )
    post_id: str | None = Field(default=None, index=True)  # set for publish_post
    type: str = Field(max_length=32)  # process_video | render_clip | publish_post
    stage: str = Field(default="get", max_length=32)
    status: str = Field(default="queued", index=True, max_length=32)
    attempts: int = Field(default=0, ge=0)
    progress: int = Field(default=0, ge=0, le=100)
    error: str | None = Field(default=None)
    updated_at: str = Field(default_factory=utc_now_iso)


class YouTubeAccount(SQLModel, table=True):
    __tablename__ = "youtube_accounts"

    user_id: str = Field(
        primary_key=True,
        foreign_key="users.id",
        ondelete="CASCADE",
    )
    channel_name: str = Field(default="", max_length=200)
    encrypted_access_token: str = Field(default="")
    encrypted_refresh_token: str = Field(default="")
    token_expires_at: str | None = Field(default=None)


class Post(SQLModel, table=True):
    __tablename__ = "posts"

    id: str = Field(default_factory=new_id, primary_key=True)
    clip_id: str = Field(foreign_key="clips.id", ondelete="CASCADE", index=True)
    user_id: str = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    title: str = Field(default="", max_length=100)
    description: str = Field(default="")
    made_for_kids: bool = Field(default=False)
    publish_at: str | None = Field(default=None, index=True)
    status: str = Field(default="draft", index=True, max_length=32)
    youtube_id: str | None = Field(default=None)
    upload_url: str | None = Field(default=None)
    error: str | None = Field(default=None)


class SavedLook(SQLModel, table=True):
    __tablename__ = "saved_looks"

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    name: str = Field(max_length=60)
    style: str = Field(default="bold_pop", max_length=32)
    caption_position: str = Field(default="lower", max_length=16)
    color_look: str = Field(default="none", max_length=16)
    progress_bar: bool = Field(default=False)
    punch_in: bool = Field(default=False)
    tighten: bool = Field(default=False)
    sfx: str = Field(default="none", max_length=64)
    music: str = Field(default="none", max_length=64)
    even_loudness: bool = Field(default=True)
    denoise: bool = Field(default=False)
    created_at: str = Field(default_factory=utc_now_iso)
