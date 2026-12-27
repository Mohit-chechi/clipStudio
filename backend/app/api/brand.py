from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession

from app.api.deps import get_videos_dir, http_error, not_found
from app.auth import get_current_user
from app.config import DATA_DIR
from app.db import get_engine
from app.models import User, Video
from app.pipeline.render import ASSETS_MUSIC_DIR, ASSETS_SFX_DIR, list_audio_assets

router = APIRouter(prefix="/api", tags=["brand"])

MAX_LOGO_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CUSTOM_WORDS = 50
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class CustomWordsRequest(BaseModel):
    custom_words: str = Field(default="", max_length=1000)


@router.get("/words")
def get_custom_words(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        return {"custom_words": user.custom_words or ""}


@router.patch("/words")
def update_custom_words(
    payload: CustomWordsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    cleaned_items = [part.strip() for part in payload.custom_words.split(",") if part.strip()]
    if len(cleaned_items) > MAX_CUSTOM_WORDS:
        raise http_error(
            400,
            "too_many_words",
            f"Keep your word list to {MAX_CUSTOM_WORDS} names or special words or fewer.",
        )
    value = ", ".join(cleaned_items)
    if len(value) > 1000:
        raise http_error(400, "words_too_long", "Your word list is too long.")
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        user.custom_words = value
        db.add(user)
        db.commit()
        db.refresh(user)
        return {"custom_words": user.custom_words}


@router.get("/storage")
def get_storage_usage(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    from sqlmodel import select

    root = videos_dir.resolve()
    with DBSession(engine) as db:
        videos = list(
            db.exec(
                select(Video)
                .where(Video.user_id == current_user.id)
                .order_by(Video.created_at.desc())
            ).all()
        )
    projects: list[dict[str, Any]] = []
    total_bytes = 0
    total_source_bytes = 0
    for video in videos:
        vdir = (root / video.id).resolve()
        proj_bytes = 0
        src_bytes = 0
        if vdir.is_relative_to(root) and vdir.is_dir():
            for item in vdir.rglob("*"):
                if not item.is_file():
                    continue
                try:
                    sz = item.stat().st_size
                except OSError:
                    continue
                proj_bytes += sz
                if item.parent == vdir and item.name.startswith("source."):
                    src_bytes += sz
        total_bytes += proj_bytes
        total_source_bytes += src_bytes
        projects.append(
            {
                "video_id": video.id,
                "title": video.title,
                "status": video.status,
                "total_bytes": proj_bytes,
                "source_bytes": src_bytes,
            }
        )
    return {
        "total_bytes": total_bytes,
        "source_bytes": total_source_bytes,
        "projects": projects,
    }


def get_brand_dir() -> Path:
    return DATA_DIR / "brand"


class BrandPatchRequest(BaseModel):
    brand_color: str = Field(default="", max_length=16)


@router.get("/assets/audio")
def list_available_audio_assets(
    _current_user: Annotated[User, Depends(get_current_user)],
) -> dict[str, list[str]]:
    return {
        "sfx": list_audio_assets(ASSETS_SFX_DIR),
        "music": list_audio_assets(ASSETS_MUSIC_DIR),
    }


@router.get("/brand")
def get_brand_kit(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        return {
            "brand_color": user.brand_color or "",
            "has_logo": bool(user.brand_logo_path),
        }


@router.patch("/brand")
def update_brand_kit(
    payload: BrandPatchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    color = payload.brand_color.strip().upper()
    if color and not _HEX_COLOR_RE.fullmatch(color):
        raise http_error(400, "invalid_color", "Brand colour must look like #FFD60A.")
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        user.brand_color = color
        db.add(user)
        db.commit()
        db.refresh(user)
        return {
            "brand_color": user.brand_color,
            "has_logo": bool(user.brand_logo_path),
        }


@router.post("/brand/logo")
async def upload_brand_logo(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    brand_dir: Annotated[Path, Depends(get_brand_dir)],
) -> dict[str, Any]:
    raw = await request.body()
    if not raw:
        raise http_error(400, "empty_logo", "Choose a PNG logo file to upload.")
    if len(raw) > MAX_LOGO_BYTES:
        raise http_error(400, "logo_too_large", "Logo file must be 2 MB or smaller.")
    if not raw.startswith(_PNG_MAGIC):
        raise http_error(400, "invalid_logo", "Logo must be a valid PNG image.")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise http_error(400, "invalid_logo", "Logo must be a valid PNG image.") from exc

    root = brand_dir.resolve()
    user_dir = (root / current_user.id).resolve()
    if not user_dir.is_relative_to(root):
        raise http_error(400, "invalid_user", "Could not save the logo.")
    user_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = user_dir / "logo.tmp.png"
    final_path = user_dir / "logo.png"
    tmp_path.write_bytes(raw)
    tmp_path.replace(final_path)

    rel_path = f"{current_user.id}/logo.png"
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        user.brand_logo_path = rel_path
        db.add(user)
        db.commit()
        db.refresh(user)
        return {"brand_color": user.brand_color or "", "has_logo": True}


@router.get("/brand/logo")
def get_brand_logo(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    brand_dir: Annotated[Path, Depends(get_brand_dir)],
) -> FileResponse:
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
    if user is None or not user.brand_logo_path:
        raise not_found("Brand logo was not found.")
    root = brand_dir.resolve()
    target = (root / user.brand_logo_path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise not_found("Brand logo was not found.")
    return FileResponse(
        target,
        media_type="image/png",
        headers={"Cache-Control": "private, no-cache"},
    )


@router.delete("/brand/logo")
def delete_brand_logo(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    brand_dir: Annotated[Path, Depends(get_brand_dir)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        if user is None:
            raise not_found("Account was not found.")
        rel = user.brand_logo_path
        user.brand_logo_path = None
        db.add(user)
        db.commit()
        brand_color = user.brand_color or ""
    if rel:
        root = brand_dir.resolve()
        target = (root / rel).resolve()
        if target.is_relative_to(root) and target.is_file():
            target.unlink(missing_ok=True)
    return {"brand_color": brand_color, "has_logo": False}
