from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import cv2
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import get_videos_dir, http_error, not_found, serve_range_file
from app.api.videos import (
    _resolve_under_base,
    _serialize_clip,
    _serialize_job,
    safe_filename_slug,
)
from app.auth import get_current_user
from app.db import get_engine
from app.models import Clip, Job, User, Video
from app.pipeline.crop import CropMode
from app.pipeline.render import RenderError, render_tracked_vertical
from app.pipeline.text import safe_edits
from app.pipeline.thumbnail import ThumbnailError, render_thumbnail
from app.pipeline.transcribe import load_transcript
from app.providers.gemini import GeminiClipProvider
from app.providers.llm_base import LLMProviderError

router = APIRouter(prefix="/api/clips", tags=["clips"])

_SAFE_FRAME_RE = re.compile(r"^frame_[0-9]+\.jpg$")


class PatchClipRequest(BaseModel):
    start: float | None = Field(default=None, ge=0.0)
    end: float | None = Field(default=None, gt=0.0)
    headline: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    hashtags: list[str] | None = Field(default=None, min_length=3, max_length=3)
    style: Literal["bold_pop", "boxed", "clean", "neon_lime", "minimal"] | None = None
    caption_position: Literal["lower", "middle"] | None = None
    caption_edits: dict[str, str] | None = None
    crop_mode: Literal["auto", "manual", "full", "dual"] | None = None
    crop_x: float | None = Field(default=None, ge=0.0, le=1.0)
    color_look: Literal["none", "bright", "warm", "mono"] | None = None
    progress_bar: bool | None = None
    punch_in: bool | None = None
    tighten: bool | None = None
    sfx: str | None = Field(default=None, max_length=64)
    music: str | None = Field(default=None, max_length=64)
    even_loudness: bool | None = None
    denoise: bool | None = None
    highlight_important: bool | None = None
    decision: Literal["pending", "approved", "rejected"] | None = None


class RenderThumbnailRequest(BaseModel):
    frame_name: str = "frame_1.jpg"
    line1: str = Field(min_length=1, max_length=60)
    line2: str = Field(default="", max_length=60)
    line1_color: str = "#FFFFFF"
    line2_color: str = "#FFD60A"
    position: Literal["top", "middle", "bottom"] = "top"


class CaptureFrameRequest(BaseModel):
    time: float = Field(ge=0.0)


def get_owned_clip(engine: Engine, clip_id: str, user_id: str) -> tuple[Clip, Video]:
    with DBSession(engine) as db:
        row = db.exec(
            select(Clip, Video)
            .join(Video, Clip.video_id == Video.id)
            .where(Clip.id == clip_id, Video.user_id == user_id)
        ).first()
    if row is None:
        raise not_found("Clip was not found.")
    return row[0], row[1]


@router.get("")
def list_all_clips(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, list[dict[str, Any]]]:
    with DBSession(engine) as db:
        rows = db.exec(
            select(Clip, Video.title)
            .join(Video, Clip.video_id == Video.id)
            .where(Video.user_id == current_user.id)
            .order_by(Clip.score.desc())
        ).all()
    clips_out: list[dict[str, Any]] = []
    for clip, project_title in rows:
        item = _serialize_clip(clip)
        item["project_title"] = project_title
        clips_out.append(item)
    return {"clips": clips_out}


@router.patch("/{clip_id}")
def patch_clip(
    clip_id: str,
    payload: PatchClipRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        row = db.exec(
            select(Clip, Video)
            .join(Video, Clip.video_id == Video.id)
            .where(Clip.id == clip_id, Video.user_id == current_user.id)
        ).first()
        if row is None:
            raise not_found("Clip was not found.")
        clip, video = row[0], row[1]

        new_start = clip.start if payload.start is None else payload.start
        new_end = clip.end if payload.end is None else payload.end
        if payload.start is not None or payload.end is not None:
            if new_end <= new_start:
                raise http_error(400, "invalid_range", "End time must be after start time.")
            length = new_end - new_start
            min_length = 3.0 if video.mode == "short" else 20.0
            if length < min_length or length > 90.0:
                raise http_error(
                    400,
                    "invalid_length",
                    f"Clips must be between {int(min_length)} and 90 seconds long.",
                )
            if video.duration is not None and new_end > video.duration + 0.5:
                raise http_error(
                    400,
                    "range_out_of_bounds",
                    "End time cannot go past the end of the video.",
                )
            clip.start = round(new_start, 3)
            clip.end = round(new_end, 3)

        if payload.headline is not None:
            clip.headline = payload.headline.strip()
        if payload.description is not None:
            clip.description = payload.description
        if payload.hashtags is not None:
            clip.hashtags = json.dumps([h.strip() for h in payload.hashtags], ensure_ascii=False)
        if payload.style is not None:
            clip.style = payload.style
        if payload.caption_position is not None:
            clip.caption_position = payload.caption_position
        if payload.caption_edits is not None:
            cleaned = {str(k): str(v) for k, v in payload.caption_edits.items()}
            clip.caption_edits = json.dumps(cleaned, ensure_ascii=False)
        if payload.crop_mode is not None:
            clip.crop_mode = payload.crop_mode
        if payload.crop_x is not None:
            clip.crop_x = round(payload.crop_x, 4)
        if payload.color_look is not None:
            clip.color_look = payload.color_look
        if payload.progress_bar is not None:
            clip.progress_bar = payload.progress_bar
        if payload.punch_in is not None:
            clip.punch_in = payload.punch_in
        if payload.tighten is not None:
            clip.tighten = payload.tighten
        if payload.sfx is not None:
            if "/" in payload.sfx or "\\" in payload.sfx or ".." in payload.sfx:
                raise http_error(400, "invalid_audio", "Selected sound effect name is invalid.")
            clip.sfx = payload.sfx.strip() or "none"
        if payload.music is not None:
            if "/" in payload.music or "\\" in payload.music or ".." in payload.music:
                raise http_error(400, "invalid_audio", "Selected music track name is invalid.")
            clip.music = payload.music.strip() or "none"
        if payload.even_loudness is not None:
            clip.even_loudness = payload.even_loudness
        if payload.denoise is not None:
            clip.denoise = payload.denoise
        if payload.highlight_important is not None:
            clip.highlight_important = payload.highlight_important
        if payload.decision is not None:
            clip.decision = payload.decision

        db.add(clip)
        db.commit()
        db.refresh(clip)
        return {"clip": _serialize_clip(clip)}


@router.post("/{clip_id}/romanize")
def romanize_clip_captions(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")

    words = [
        w
        for w in load_transcript(transcript_path)
        if w.start >= clip.start and w.end <= clip.end
    ]
    if not words:
        raise http_error(400, "no_words", "No caption words were found in this clip.")

    try:
        romanized = GeminiClipProvider().romanize_words([w.text for w in words])
    except LLMProviderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception as exc:
        raise http_error(
            400,
            "romanize_failed",
            "Could not convert these captions right now. Please try again.",
        ) from exc

    if len(romanized) != len(words):
        raise http_error(
            400,
            "romanize_count_mismatch",
            "Word count did not match. No captions were changed.",
        )

    try:
        edits = json.loads(clip.caption_edits or "{}")
    except json.JSONDecodeError:
        edits = {}
    if not isinstance(edits, dict):
        edits = {}
    for word, converted in zip(words, romanized, strict=True):
        if converted != word.text:
            edits[str(word.i)] = converted

    with DBSession(engine) as db:
        db_clip = db.get(Clip, clip.id)
        if db_clip is None:
            raise not_found("Clip was not found.")
        db_clip.caption_edits = json.dumps(edits, ensure_ascii=False)
        db.add(db_clip)
        db.commit()
        db.refresh(db_clip)
        return {"clip": _serialize_clip(db_clip)}


@router.post("/{clip_id}/fix-spelling")
def fix_clip_spelling(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")

    words = [
        w
        for w in load_transcript(transcript_path)
        if w.start >= clip.start and w.end <= clip.end
    ]
    if not words:
        raise http_error(400, "no_words", "No caption words were found in this clip.")

    try:
        existing_edits = json.loads(clip.caption_edits or "{}")
    except json.JSONDecodeError:
        existing_edits = {}
    if not isinstance(existing_edits, dict):
        existing_edits = {}

    old_words = {
        w.i: str(existing_edits[str(w.i)]) if str(w.i) in existing_edits else w.text
        for w in words
    }

    with DBSession(engine) as db:
        user = db.get(User, current_user.id)
        custom_words = (user.custom_words or "").strip() if user is not None else ""

    try:
        suggested = GeminiClipProvider().fix_spelling(
            list(old_words.values()),
            custom_words=custom_words,
        )
    except LLMProviderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception as exc:
        raise http_error(
            400,
            "spelling_failed",
            "Could not check spellings right now. Please try again.",
        ) from exc

    try:
        filtered = safe_edits(old_words, suggested)
    except ValueError as exc:
        raise http_error(400, "spelling_count_mismatch", str(exc)) from exc

    changes = [
        {"i": int(idx), "old": old_words[int(idx)], "new": new_val}
        for idx, new_val in filtered.items()
    ]
    return {"changes": changes}


@router.post("/{clip_id}/titles")
def suggest_clip_titles(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, list[str]]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")
    words = [
        w.text
        for w in load_transcript(transcript_path)
        if w.start >= clip.start and w.end <= clip.end
    ]
    text = " ".join(words)
    if not text.strip():
        raise http_error(400, "no_words", "No words found inside this clip.")
    try:
        titles = GeminiClipProvider().suggest_titles(text, count=5)
    except LLMProviderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception as exc:
        raise http_error(
            400,
            "titles_failed",
            "Could not suggest titles right now. Please try again.",
        ) from exc
    return {"titles": titles}


@router.post("/{clip_id}/highlights")
def pick_clip_highlights(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")
    try:
        edits = json.loads(clip.caption_edits or "{}")
    except json.JSONDecodeError:
        edits = {}
    words = [
        (w.i, str(edits.get(str(w.i), w.text)) if isinstance(edits, dict) else w.text)
        for w in load_transcript(transcript_path)
        if w.start >= clip.start and w.end <= clip.end
    ]
    if not words:
        raise http_error(400, "no_words", "No words found inside this clip.")
    try:
        indices = GeminiClipProvider().pick_important_words(words)
    except LLMProviderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception as exc:
        raise http_error(
            400,
            "highlights_failed",
            "Could not pick important words right now. Please try again.",
        ) from exc
    with DBSession(engine) as db:
        db_clip = db.get(Clip, clip.id)
        if db_clip is None:
            raise not_found("Clip was not found.")
        db_clip.highlight_words = json.dumps(indices)
        db_clip.highlight_important = True
        db.add(db_clip)
        db.commit()
        db.refresh(db_clip)
        return {"clip": _serialize_clip(db_clip)}


@router.get("/{clip_id}/export")
def export_clip_aspect(
    clip_id: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
    aspect: Literal["9:16", "1:1", "16:9"] = "9:16",
) -> Response:
    from app.pipeline.captions import write_ass_captions
    from app.pipeline.render import burn_in_captions, render_aspect_export

    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    slug = safe_filename_slug(clip.headline, fallback="clip")
    if aspect == "9:16":
        file_path = _resolve_under_base(videos_dir, clip.file_path)
        if file_path is None:
            raise not_found("Rendered clip video is not ready yet.")
        return serve_range_file(file_path, request, media_type="video/mp4", download_name=f"{slug}.mp4")

    root = videos_dir.resolve()
    work_path = (root / video.id / "work.mp4").resolve()
    if not work_path.is_relative_to(root) or not work_path.is_file():
        raise not_found("Working video file was not found.")
    tag = aspect.replace(":", "x")
    clip_dir = (root / video.id / "clips" / clip.id).resolve()
    clip_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = clip_dir / f"clip_{tag}.mp4"
    if not out_mp4.is_file():
        raw_aspect = clip_dir / f"raw_{tag}.tmp.mp4"
        ass_aspect = clip_dir / f"captions_{tag}.tmp.ass"
        w_res, h_res = (1080, 1080) if aspect == "1:1" else (1920, 1080)
        try:
            render_aspect_export(work_path, clip.start, clip.end, raw_aspect, aspect)
            transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
            if transcript_path is not None:
                from app.worker import _apply_caption_edits

                words = _apply_caption_edits(load_transcript(transcript_path), clip.caption_edits)
                write_ass_captions(
                    words,
                    clip.start,
                    clip.end,
                    ass_aspect,
                    style=clip.style,  # type: ignore[arg-type]
                    caption_position=clip.caption_position,  # type: ignore[arg-type]
                    headline=clip.headline,
                    play_res_x=w_res,
                    play_res_y=h_res,
                )
                burn_in_captions(raw_aspect, ass_aspect, out_mp4)
            else:
                raw_aspect.replace(out_mp4)
        except RenderError as exc:
            raise http_error(400, exc.code, str(exc)) from exc
        finally:
            raw_aspect.unlink(missing_ok=True)
            ass_aspect.unlink(missing_ok=True)

    return serve_range_file(out_mp4, request, media_type="video/mp4", download_name=f"{slug}-{tag}.mp4")


@router.post("/{clip_id}/post-kit")
def build_clip_post_kit(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, str]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    transcript_text = ""
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is not None:
        transcript_text = " ".join(
            w.text
            for w in load_transcript(transcript_path)
            if w.start >= clip.start and w.end <= clip.end
        )
    try:
        hashtags = json.loads(clip.hashtags or "[]")
    except json.JSONDecodeError:
        hashtags = []
    try:
        return GeminiClipProvider().generate_post_kit(
            headline=clip.headline,
            description=clip.description,
            hashtags=[str(h) for h in hashtags] if isinstance(hashtags, list) else [],
            transcript_text=transcript_text,
        )
    except LLMProviderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception as exc:
        raise http_error(
            400,
            "post_kit_failed",
            "Could not write the post kit right now. Please try again.",
        ) from exc


@router.post("/{clip_id}/render", status_code=202)
def queue_clip_render(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    with DBSession(engine) as db:
        waiting = db.exec(
            select(Job).where(
                Job.clip_id == clip.id, Job.type == "render_clip", Job.status == "queued"
            )
        ).first()
        if waiting is not None:
            return {"job": _serialize_job(waiting)}
        job = Job(
            video_id=video.id,
            clip_id=clip.id,
            type="render_clip",
            stage="render",
            status="queued",
            progress=0,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return {"job": _serialize_job(job)}


@router.get("/{clip_id}/frames")
def list_clip_frames(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    frames_dir = (videos_dir.resolve() / video.id / "clips" / clip.id / "frames").resolve()
    if not frames_dir.is_relative_to(videos_dir.resolve()) or not frames_dir.exists():
        return {"frames": []}
    names = sorted(
        p.name for p in frames_dir.iterdir() if p.is_file() and _SAFE_FRAME_RE.match(p.name)
    )
    return {
        "frames": [
            {"name": name, "url": f"/api/clips/{clip.id}/frames/{name}"}
            for name in names
        ]
    }


@router.get("/{clip_id}/frames/{frame_name}")
def get_clip_frame(
    clip_id: str,
    frame_name: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> FileResponse:
    if not _SAFE_FRAME_RE.match(frame_name):
        raise not_found("Frame was not found.")
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    root = videos_dir.resolve()
    frame_path = (root / video.id / "clips" / clip.id / "frames" / frame_name).resolve()
    if not frame_path.is_relative_to(root) or not frame_path.exists():
        raise not_found("Frame was not found.")
    return FileResponse(frame_path, media_type="image/jpeg")


@router.post("/{clip_id}/frame")
def capture_clip_frame(
    clip_id: str,
    payload: CaptureFrameRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    clip_length = max(0.0, float(clip.end) - float(clip.start))
    if payload.time < 0.0 or payload.time > clip_length:
        raise http_error(
            400,
            "invalid_time",
            "Choose a moment inside the clip length.",
        )

    root = videos_dir.resolve()
    video_dir = (root / video.id).resolve()
    work_path = (video_dir / "work.mp4").resolve()
    if not work_path.is_relative_to(root) or not work_path.exists():
        raise not_found("Working video file was not found.")

    frames_dir = (video_dir / "clips" / clip.id / "frames").resolve()
    frames_dir.mkdir(parents=True, exist_ok=True)
    tmp_piece = (video_dir / "clips" / clip.id / "frame_capture.tmp.mp4").resolve()
    out_frame = (frames_dir / "frame_9.jpg").resolve()
    tmp_frame = (frames_dir / "frame_9.tmp.jpg").resolve()

    abs_start = float(clip.start) + float(payload.time)
    max_end = float(video.duration) if video.duration else float(clip.end)
    abs_end = min(max_end, abs_start + 0.5)
    if abs_end <= abs_start:
        abs_start = max(0.0, abs_end - 0.5)

    crop_mode: CropMode = clip.crop_mode  # type: ignore[assignment]
    try:
        render_tracked_vertical(
            work_path,
            abs_start,
            abs_end,
            tmp_piece,
            crop_mode=crop_mode,
            crop_x=float(clip.crop_x),
        )
        cap = cv2.VideoCapture(str(tmp_piece))
        try:
            ok, frame = cap.read()
        finally:
            cap.release()
        if not ok or frame is None:
            raise http_error(400, "frame_extract_failed", "Could not capture that frame.")
        if not cv2.imwrite(str(tmp_frame), frame, [cv2.IMWRITE_JPEG_QUALITY, 92]):
            raise http_error(400, "frame_extract_failed", "Could not save that frame.")
        tmp_frame.replace(out_frame)
    except RenderError as exc:
        raise http_error(400, exc.code, str(exc)) from exc
    finally:
        tmp_piece.unlink(missing_ok=True)
        tmp_frame.unlink(missing_ok=True)

    return {"frame": {"name": "frame_9.jpg", "url": f"/api/clips/{clip.id}/frames/frame_9.jpg"}}


@router.post("/{clip_id}/thumbnail")
def generate_clip_thumbnail(
    clip_id: str,
    payload: RenderThumbnailRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    if not _SAFE_FRAME_RE.match(payload.frame_name):
        raise http_error(400, "invalid_frame", "Selected thumbnail frame is invalid.")

    clip, video = get_owned_clip(engine, clip_id, current_user.id)
    root = videos_dir.resolve()
    clip_dir = (root / video.id / "clips" / clip.id).resolve()
    frame_path = (clip_dir / "frames" / payload.frame_name).resolve()
    if not frame_path.is_relative_to(root) or not frame_path.exists():
        raise not_found("Thumbnail frame was not found.")

    thumb_path = clip_dir / "thumbnail.jpg"
    try:
        render_thumbnail(
            frame_path,
            thumb_path,
            line1=payload.line1,
            line2=payload.line2,
            line1_color=payload.line1_color,
            line2_color=payload.line2_color,
            position=payload.position,
        )
    except ThumbnailError as exc:
        raise http_error(400, exc.code, str(exc)) from exc

    thumb_text = {
        "line1": payload.line1.strip(),
        "line2": payload.line2.strip(),
        "line1_color": payload.line1_color.upper(),
        "line2_color": payload.line2_color.upper(),
        "position": payload.position,
    }
    rel_thumb = thumb_path.resolve().relative_to(root).as_posix()
    with DBSession(engine) as db:
        db_clip = db.get(Clip, clip.id)
        if db_clip is None:
            raise not_found("Clip was not found.")
        db_clip.thumb_choice = payload.frame_name
        db_clip.thumb_text = json.dumps(thumb_text, ensure_ascii=False)
        db_clip.thumb_path = rel_thumb
        db_clip.version += 1
        db.add(db_clip)
        db.commit()
        db.refresh(db_clip)
        return {"clip": _serialize_clip(db_clip)}


@router.get("/{clip_id}/file")
def stream_clip_file(
    clip_id: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
    download: bool = False,
) -> Response:
    clip, _video = get_owned_clip(engine, clip_id, current_user.id)
    file_path = _resolve_under_base(videos_dir, clip.file_path)
    if file_path is None:
        raise not_found("Rendered clip video is not ready yet.")
    name = f"{safe_filename_slug(clip.headline, fallback='clip')}.mp4" if download else None
    return serve_range_file(file_path, request, media_type="video/mp4", download_name=name)


@router.get("/{clip_id}/srt")
def get_clip_srt(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
    download: bool = False,
) -> FileResponse:
    clip, _video = get_owned_clip(engine, clip_id, current_user.id)
    srt_path = _resolve_under_base(videos_dir, clip.srt_path)
    if srt_path is None:
        raise not_found("Subtitle file is not ready yet.")
    filename = f"{safe_filename_slug(clip.headline, fallback='clip')}.srt" if download else None
    return FileResponse(
        srt_path,
        media_type="application/x-subrip; charset=utf-8",
        filename=filename,
        headers={"Cache-Control": "private, no-cache"},
    )


@router.get("/{clip_id}/thumbnail")
def get_clip_thumbnail(
    clip_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
    download: bool = False,
) -> FileResponse:
    clip, _video = get_owned_clip(engine, clip_id, current_user.id)
    thumb_path = _resolve_under_base(videos_dir, clip.thumb_path)
    if thumb_path is None:
        raise not_found("Thumbnail is not ready yet.")
    filename = f"{safe_filename_slug(clip.headline, fallback='thumbnail')}.jpg" if download else None
    return FileResponse(
        thumb_path,
        media_type="image/jpeg",
        filename=filename,
        headers={"Cache-Control": "private, no-cache"},
    )
