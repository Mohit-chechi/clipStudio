from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import http_error, not_found
from app.auth import get_current_user
from app.db import get_engine
from app.models import SavedLook, User

router = APIRouter(prefix="/api/looks", tags=["looks"])

MAX_LOOKS_PER_USER = 20


class CreateLookRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    style: Literal["bold_pop", "boxed", "clean", "neon_lime", "minimal"] = "bold_pop"
    caption_position: Literal["lower", "middle"] = "lower"
    color_look: Literal["none", "bright", "warm", "mono"] = "none"
    progress_bar: bool = False
    punch_in: bool = False
    tighten: bool = False
    sfx: str = Field(default="none", max_length=64)
    music: str = Field(default="none", max_length=64)
    even_loudness: bool = True
    denoise: bool = False


def _serialize_look(look: SavedLook) -> dict[str, Any]:
    return {
        "id": look.id,
        "name": look.name,
        "style": look.style,
        "caption_position": look.caption_position,
        "color_look": look.color_look,
        "progress_bar": look.progress_bar,
        "punch_in": look.punch_in,
        "tighten": look.tighten,
        "sfx": look.sfx,
        "music": look.music,
        "even_loudness": bool(look.even_loudness),
        "denoise": bool(look.denoise),
        "created_at": look.created_at,
    }


def _clean_audio_name(value: str, label: str) -> str:
    if "/" in value or "\\" in value or ".." in value:
        raise http_error(400, "invalid_audio", f"Selected {label} name is invalid.")
    return value.strip() or "none"


@router.get("")
def list_looks(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, list[dict[str, Any]]]:
    with DBSession(engine) as db:
        rows = db.exec(
            select(SavedLook)
            .where(SavedLook.user_id == current_user.id)
            .order_by(SavedLook.created_at.desc())
        ).all()
    return {"looks": [_serialize_look(row) for row in rows]}


@router.post("", status_code=201)
def create_look(
    payload: CreateLookRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise http_error(400, "invalid_name", "Give this look a name first.")
    sfx = _clean_audio_name(payload.sfx, "sound effect")
    music = _clean_audio_name(payload.music, "music track")

    with DBSession(engine) as db:
        existing = db.exec(
            select(SavedLook).where(SavedLook.user_id == current_user.id)
        ).all()
        if len(existing) >= MAX_LOOKS_PER_USER:
            raise http_error(
                400,
                "too_many_looks",
                f"You can save up to {MAX_LOOKS_PER_USER} looks. Delete one first.",
            )
        look = SavedLook(
            user_id=current_user.id,
            name=name,
            style=payload.style,
            caption_position=payload.caption_position,
            color_look=payload.color_look,
            progress_bar=payload.progress_bar,
            punch_in=payload.punch_in,
            tighten=payload.tighten,
            sfx=sfx,
            music=music,
            even_loudness=payload.even_loudness,
            denoise=payload.denoise,
        )
        db.add(look)
        db.commit()
        db.refresh(look)
        return {"look": _serialize_look(look)}


@router.delete("/{look_id}")
def delete_look(
    look_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, bool]:
    with DBSession(engine) as db:
        look = db.get(SavedLook, look_id)
        if look is None or look.user_id != current_user.id:
            raise not_found("Saved look was not found.")
        db.delete(look)
        db.commit()
    return {"ok": True}
