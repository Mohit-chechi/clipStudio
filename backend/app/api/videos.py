from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select
from starlette.background import BackgroundTask

from app.api.deps import get_videos_dir, http_error, not_found, serve_range_file
from app.auth import get_current_user
from app.db import get_engine
from app.models import Clip, Job, User, Video
from app.pipeline.ingest import IngestError, validate_video_id, validate_youtube_url
from app.pipeline.transcribe import build_sentences, load_transcript

router = APIRouter(prefix="/api/videos", tags=["videos"])

# keeps English and Hindi letters and digits
_SAFE_SLUG_RE = re.compile(r"[^\w\u0900-\u097F-]+")


class CreateVideoRequest(BaseModel):
    source_url: str = Field(min_length=1, max_length=500)
    title: str | None = Field(default=None, max_length=300)
    clip_count: int = Field(default=5, ge=2, le=10)
    length_choice: Literal["short", "medium", "long"] = "medium"
    style: Literal["bold_pop", "boxed", "clean", "neon_lime", "minimal"] = "bold_pop"
    language: Literal["auto", "en", "hi"] = "auto"
    mode: Literal["long", "short"] = "long"
    focus: str = Field(default="", max_length=200)
    video_type: Literal["auto", "podcast", "interview", "lecture", "vlog"] = "auto"
    range_start: float | None = Field(default=None, ge=0.0)
    range_end: float | None = Field(default=None, gt=0.0)
    rights_confirmed: bool = False


class CreateManualClipRequest(BaseModel):
    start: float = Field(ge=0.0)
    end: float = Field(gt=0.0)
    headline: str = Field(default="Custom clip", min_length=1, max_length=120)


class ExportClipsRequest(BaseModel):
    clip_ids: list[str] | None = None


def safe_filename_slug(text: str, *, fallback: str = "clip", max_len: int = 60) -> str:
    """Turn arbitrary text into a safe filename stem using only `[A-Za-z0-9_-]`."""
    cleaned = _SAFE_SLUG_RE.sub("-", text.strip()).strip("-_")
    return (cleaned[:max_len].strip("-_")) or fallback


def _safe_json(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default


def _serialize_job(job: Job | None) -> dict[str, Any] | None:
    if job is None:
        return None
    return {
        "id": job.id,
        "video_id": job.video_id,
        "clip_id": job.clip_id,
        "type": job.type,
        "stage": job.stage,
        "status": job.status,
        "attempts": job.attempts,
        "progress": job.progress,
        "error": job.error,
        "updated_at": job.updated_at,
    }


def _serialize_video(
    video: Video,
    job: Job | None,
    clip_count_total: int = 0,
    cover_clip_id: str | None = None,
) -> dict[str, Any]:
    return {
        "id": video.id,
        "source_type": video.source_type,
        "source_url": video.source_url,
        "title": video.title,
        "duration": video.duration,
        "status": video.status,
        "clip_count": video.clip_count,
        "clip_count_ready": clip_count_total,
        "cover_clip_id": cover_clip_id,
        "length_choice": video.length_choice,
        "style": video.style,
        "language": video.language,
        "mode": video.mode,
        "focus": video.focus or "",
        "video_type": video.video_type or "auto",
        "range_start": video.range_start,
        "range_end": video.range_end,
        "rights_confirmed": video.rights_confirmed,
        "created_at": video.created_at,
        "job": _serialize_job(job),
    }


@router.get("/{video_id}/waveform")
def get_video_waveform(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
    bars: int = 400,
) -> dict[str, Any]:
    from app.pipeline.audio import peaks, read_mono

    video = get_owned_video(engine, video_id, current_user.id)
    safe_bars = max(40, min(800, bars))
    root = videos_dir.resolve()
    vdir = (root / video.id).resolve()
    if not vdir.is_relative_to(root):
        raise not_found("Project was not found.")
    cache_file = vdir / "waveform.json"
    if cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached.get("peaks"), list):
                return {"peaks": cached["peaks"], "duration": video.duration or 0.0}
        except (OSError, json.JSONDecodeError):
            pass

    media = vdir / "audio.wav"
    if not media.is_file():
        media = vdir / "work.mp4"
    if not media.is_file():
        raise not_found("Audio is not ready for this project.")
    try:
        heights = peaks(read_mono(media), bars=safe_bars)
    except Exception as exc:
        raise http_error(400, "waveform_failed", "Could not build the waveform.") from exc
    tmp = vdir / "waveform.tmp.json"
    try:
        tmp.write_text(json.dumps({"peaks": heights}), encoding="utf-8")
        tmp.replace(cache_file)
    except OSError:
        tmp.unlink(missing_ok=True)
    return {"peaks": heights, "duration": video.duration or 0.0}


def _cover_clip_id(db: DBSession, video_id: str) -> str | None:
    top_clip = db.exec(
        select(Clip)
        .where(Clip.video_id == video_id, Clip.thumb_path.is_not(None))  # type: ignore[union-attr]
        .order_by(Clip.score.desc())
    ).first()
    if top_clip is not None:
        return top_clip.id
    return None


def _serialize_clip(clip: Clip) -> dict[str, Any]:
    return {
        "id": clip.id,
        "video_id": clip.video_id,
        "start": clip.start,
        "end": clip.end,
        "duration": round(clip.end - clip.start, 3),
        "headline": clip.headline,
        "reason": clip.reason,
        "description": clip.description,
        "hashtags": _safe_json(clip.hashtags, []),
        "hook": clip.hook,
        "pacing": clip.pacing,
        "engagement": clip.engagement,
        "score": clip.score,
        "style": clip.style,
        "caption_position": clip.caption_position,
        "caption_edits": _safe_json(clip.caption_edits, {}),
        "crop_mode": clip.crop_mode,
        "crop_x": clip.crop_x,
        "color_look": clip.color_look,
        "progress_bar": bool(clip.progress_bar),
        "punch_in": bool(clip.punch_in),
        "tighten": bool(clip.tighten),
        "sfx": clip.sfx or "none",
        "music": clip.music or "none",
        "even_loudness": bool(clip.even_loudness),
        "denoise": bool(clip.denoise),
        "highlight_important": bool(clip.highlight_important),
        "highlight_words": _safe_json(clip.highlight_words, []),
        "is_manual": bool(clip.is_manual),
        "thumb_choice": clip.thumb_choice,
        "thumb_text": _safe_json(clip.thumb_text, {}),
        "decision": clip.decision,
        "version": clip.version,
        "has_file": bool(clip.file_path),
        "has_srt": bool(clip.srt_path),
        "has_thumb": bool(clip.thumb_path),
    }


def get_owned_video(engine: Engine, video_id: str, user_id: str) -> Video:
    with DBSession(engine) as db:
        video = db.exec(
            select(Video).where(Video.id == video_id, Video.user_id == user_id)
        ).first()
    if video is None:
        raise not_found("Project was not found.")
    return video


def _latest_process_job(db: DBSession, video_id: str) -> Job | None:
    return db.exec(
        select(Job)
        .where(Job.video_id == video_id, Job.type == "process_video")
        .order_by(Job.updated_at.desc())
    ).first()


def _resolve_under_base(base_dir: Path, rel_path: str | None) -> Path | None:
    if not rel_path:
        return None
    root = base_dir.resolve()
    candidate = (root / rel_path).resolve()
    if not candidate.is_relative_to(root):
        return None
    return candidate if candidate.exists() and candidate.is_file() else None


@router.post("", status_code=201)
def create_video_from_link(
    payload: CreateVideoRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    if not payload.rights_confirmed:
        raise http_error(
            400,
            "rights_required",
            "Confirm that this is your video or you have permission to use it.",
        )
    try:
        normalized_url = validate_youtube_url(payload.source_url)
    except IngestError as exc:
        raise http_error(400, exc.code, str(exc)) from exc

    if (
        payload.range_start is not None
        and payload.range_end is not None
        and payload.range_end <= payload.range_start
    ):
        raise http_error(400, "invalid_range", "End time must be after start time.")
    title = (payload.title or "YouTube video").strip()[:300]
    with DBSession(engine) as db:
        video = Video(
            user_id=current_user.id,
            source_type="youtube",
            source_url=normalized_url,
            title=title,
            status="waiting",
            clip_count=payload.clip_count,
            length_choice=payload.length_choice,
            language=payload.language,
            mode=payload.mode,
            focus=payload.focus.strip(),
            video_type=payload.video_type,
            range_start=payload.range_start,
            range_end=payload.range_end,
            style=payload.style,
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        job = Job(
            video_id=video.id,
            type="process_video",
            stage="get",
            status="queued",
            progress=0,
        )
        db.add(job)
        db.commit()
        db.refresh(video)
        db.refresh(job)
        return {"video": _serialize_video(video, job, 0), "job": _serialize_job(job)}


@router.get("")
def list_videos(
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        rows = list(
            db.exec(
                select(Video)
                .where(Video.user_id == current_user.id)
                .order_by(Video.created_at.desc())
            ).all()
        )
        items: list[dict[str, Any]] = []
        for video in rows:
            job = _latest_process_job(db, video.id)
            clip_total = len(
                list(db.exec(select(Clip.id).where(Clip.video_id == video.id)).all())
            )
            items.append(
                _serialize_video(video, job, clip_total, _cover_clip_id(db, video.id))
            )
    return {"videos": items}


@router.get("/{video_id}")
def get_video(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        video = db.exec(
            select(Video).where(Video.id == video_id, Video.user_id == current_user.id)
        ).first()
        if video is None:
            raise not_found("Project was not found.")
        job = _latest_process_job(db, video.id)
        clip_total = len(
            list(db.exec(select(Clip.id).where(Clip.video_id == video.id)).all())
        )
        return {
            "video": _serialize_video(video, job, clip_total, _cover_clip_id(db, video.id)),
            "job": _serialize_job(job),
        }


@router.post("/{video_id}/more-clips", status_code=202)
def queue_more_clips(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    video = get_owned_video(engine, video_id, current_user.id)
    if video.status != "ready":
        raise http_error(400, "not_ready", "Wait until this project finishes first.")
    if _resolve_under_base(videos_dir, f"{video.id}/transcript.json") is None:
        raise http_error(400, "transcript_missing", "Transcript is not ready for this project.")
    with DBSession(engine) as db:
        waiting = db.exec(
            select(Job).where(
                Job.video_id == video.id,
                Job.type == "more_clips",
                Job.status.in_(["queued", "running"]),  # type: ignore[union-attr]
            )
        ).first()
        if waiting is not None:
            return {"job": _serialize_job(waiting)}
        job = Job(
            video_id=video.id,
            type="more_clips",
            stage="choose",
            status="queued",
            progress=0,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return {"job": _serialize_job(job)}


@router.post("/{video_id}/clips", status_code=201)
def create_manual_clip(
    video_id: str,
    payload: CreateManualClipRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    video = get_owned_video(engine, video_id, current_user.id)
    if video.status != "ready":
        raise http_error(400, "not_ready", "Wait until this project finishes first.")
    if payload.end <= payload.start:
        raise http_error(400, "invalid_range", "End time must be after start time.")
    length = payload.end - payload.start
    min_len = 3.0 if video.mode == "short" else 20.0
    if length < min_len or length > 90.0:
        raise http_error(
            400,
            "invalid_length",
            f"Clips must be between {int(min_len)} and 90 seconds long.",
        )
    if video.duration is not None and payload.end > video.duration + 0.5:
        raise http_error(
            400,
            "range_out_of_bounds",
            "End time cannot go past the end of the video.",
        )
    with DBSession(engine) as db:
        clip = Clip(
            video_id=video.id,
            start=round(payload.start, 3),
            end=round(payload.end, 3),
            headline=payload.headline.strip()[:120] or "Custom clip",
            reason="Chosen by hand from the transcript.",
            description="",
            hashtags=json.dumps(["#shorts", "#clip", "#video"]),
            style=video.style,
            caption_position="lower",
            crop_mode="auto",
            crop_x=0.5,
            is_manual=True,
            score=0.0,
        )
        db.add(clip)
        db.flush()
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
        db.refresh(clip)
        db.refresh(job)
        return {"clip": _serialize_clip(clip), "job": _serialize_job(job)}


@router.delete("/{video_id}")
def delete_video(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, bool]:
    with DBSession(engine) as db:
        video = db.exec(
            select(Video).where(Video.id == video_id, Video.user_id == current_user.id)
        ).first()
        if video is None:
            raise not_found("Project was not found.")
        busy = db.exec(
            select(Job).where(Job.video_id == video.id, Job.status == "running")
        ).first()
        if busy is not None:
            raise http_error(
                409, "project_busy", "This project is still processing. Delete it when it finishes."
            )
        db.delete(video)
        db.commit()

    try:
        safe_id = validate_video_id(video_id)
        target = (videos_dir.resolve() / safe_id).resolve()
        if target.is_relative_to(videos_dir.resolve()) and target.exists():
            shutil.rmtree(target, ignore_errors=True)
    except IngestError:
        pass
    return {"ok": True}


@router.post("/{video_id}/cancel")
def cancel_video(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        video = db.exec(
            select(Video).where(Video.id == video_id, Video.user_id == current_user.id)
        ).first()
        if video is None:
            raise not_found("Project was not found.")
        job = _latest_process_job(db, video.id)
        if job is None or job.status not in ("queued", "running"):
            raise http_error(
                400,
                "cannot_cancel",
                "Only waiting or running projects can be cancelled.",
            )
        job.status = "cancelled"
        job.error = "Cancelled."
        video.status = "failed"
        db.add(job)
        db.add(video)
        db.commit()
        db.refresh(video)
        db.refresh(job)
        clip_total = len(
            list(db.exec(select(Clip.id).where(Clip.video_id == video.id)).all())
        )
        return {
            "video": _serialize_video(video, job, clip_total, _cover_clip_id(db, video.id)),
            "job": _serialize_job(job),
        }


class ReplaceWordsRequest(BaseModel):
    find: str = Field(min_length=1, max_length=120)
    replace: str = Field(default="", max_length=120)
    clip_id: str | None = None
    preview: bool = True


@router.post("/{video_id}/replace-words")
def replace_video_words(
    video_id: str,
    payload: ReplaceWordsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    video = get_owned_video(engine, video_id, current_user.id)
    needle = payload.find.strip()
    if not needle:
        raise http_error(400, "empty_find", "Type the word you want to find.")
    replacement = payload.replace.strip()

    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")

    all_words = load_transcript(transcript_path)
    total_changes = 0
    clips_affected = 0

    with DBSession(engine) as db:
        query = select(Clip).where(Clip.video_id == video.id)
        if payload.clip_id:
            query = query.where(Clip.id == payload.clip_id)
        clip_rows = list(db.exec(query).all())
        if payload.clip_id and not clip_rows:
            raise not_found("Clip was not found.")

        for clip in clip_rows:
            try:
                edits = json.loads(clip.caption_edits or "{}")
            except json.JSONDecodeError:
                edits = {}
            if not isinstance(edits, dict):
                edits = {}

            changed_in_clip = 0
            for word in all_words:
                if word.start < clip.start or word.end > clip.end:
                    continue
                key = str(word.i)
                current = str(edits[key]) if key in edits else word.text
                if current.strip(" .,!?।\"'").lower() == needle.lower() or needle.lower() in current.lower():
                    updated = re.sub(
                        re.escape(needle),
                        lambda _m: replacement,
                        current,
                        flags=re.IGNORECASE,
                    ).strip()
                    if updated and updated != current:
                        changed_in_clip += 1
                        if not payload.preview:
                            if updated == word.text:
                                edits.pop(key, None)
                            else:
                                edits[key] = updated

            if changed_in_clip > 0:
                total_changes += changed_in_clip
                clips_affected += 1
                if not payload.preview:
                    clip.caption_edits = json.dumps(edits, ensure_ascii=False)
                    db.add(clip)

        if not payload.preview and total_changes > 0:
            db.commit()

    return {
        "count": total_changes,
        "clips_affected": clips_affected,
        "applied": not payload.preview,
    }


@router.post("/{video_id}/retry")
def retry_video(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        video = db.exec(
            select(Video).where(Video.id == video_id, Video.user_id == current_user.id)
        ).first()
        if video is None:
            raise not_found("Project was not found.")
        job = _latest_process_job(db, video.id)
        if video.status != "failed" and (job is None or job.status not in ("failed", "cancelled")):
            raise http_error(
                400,
                "cannot_retry",
                "Only failed or cancelled projects can be retried.",
            )
        video.status = "waiting"
        db.add(video)
        if job is None:
            job = Job(
                video_id=video.id,
                type="process_video",
                stage="get",
                status="queued",
                attempts=0,
                progress=0,
            )
        else:
            job.status = "queued"
            job.attempts = 0
            job.error = None
        db.add(job)
        db.commit()
        db.refresh(video)
        db.refresh(job)
        clip_total = len(
            list(db.exec(select(Clip.id).where(Clip.video_id == video.id)).all())
        )
        return {"video": _serialize_video(video, job, clip_total), "job": _serialize_job(job)}


@router.get("/{video_id}/clips")
def list_video_clips(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    video = get_owned_video(engine, video_id, current_user.id)
    with DBSession(engine) as db:
        rows = list(
            db.exec(
                select(Clip)
                .where(Clip.video_id == video.id)
                .order_by(Clip.score.desc())
            ).all()
        )
    return {"clips": [_serialize_clip(c) for c in rows]}


@router.get("/{video_id}/transcript")
def get_video_transcript(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, Any]:
    video = get_owned_video(engine, video_id, current_user.id)
    transcript_path = _resolve_under_base(videos_dir, f"{video.id}/transcript.json")
    if transcript_path is None:
        raise not_found("Transcript is not ready yet.")
    words = load_transcript(transcript_path)
    sentences = build_sentences(words)
    return {
        "words": [
            {
                "i": w.i,
                "start": w.start,
                "end": w.end,
                "text": w.text,
                "probability": w.probability,
            }
            for w in words
        ],
        "sentences": [
            {
                "id": s.id,
                "start": s.start,
                "end": s.end,
                "text": s.text,
                "start_word_i": s.start_word_i,
                "end_word_i": s.end_word_i,
            }
            for s in sentences
        ],
    }


@router.get("/{video_id}/preview")
def stream_video_preview(
    video_id: str,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> Response:
    video = get_owned_video(engine, video_id, current_user.id)
    preview_path = _resolve_under_base(videos_dir, f"{video.id}/preview.mp4")
    if preview_path is None:
        raise not_found("Preview video is not ready yet.")
    return serve_range_file(preview_path, request, media_type="video/mp4")


@router.post("/{video_id}/export")
def export_clips_zip(
    video_id: str,
    payload: ExportClipsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> FileResponse:
    video = get_owned_video(engine, video_id, current_user.id)
    with DBSession(engine) as db:
        query = select(Clip).where(Clip.video_id == video.id)
        if payload.clip_ids:
            query = query.where(Clip.id.in_(payload.clip_ids))  # type: ignore[attr-defined]
        else:
            query = query.where(Clip.decision == "approved")
        clips = list(db.exec(query.order_by(Clip.score.desc())).all())

    if not clips:
        raise http_error(
            400,
            "no_clips_to_export",
            "Select at least one approved clip to export.",
        )

    tmp_fd, tmp_name = tempfile.mkstemp(prefix="clipstudio_export_", suffix=".zip")
    zip_path = Path(tmp_name)
    try:
        posting_sections: list[str] = []
        with zipfile.ZipFile(zip_path, mode="w") as zf:
            for idx, clip in enumerate(clips, start=1):
                prefix = f"{idx:02d}-{safe_filename_slug(clip.headline, fallback='clip')}"
                mp4 = _resolve_under_base(videos_dir, clip.file_path)
                srt = _resolve_under_base(videos_dir, clip.srt_path)
                thumb = _resolve_under_base(videos_dir, clip.thumb_path)
                if mp4 is not None:
                    zf.write(mp4, arcname=f"{prefix}.mp4", compress_type=zipfile.ZIP_STORED)
                if srt is not None:
                    zf.write(srt, arcname=f"{prefix}.srt", compress_type=zipfile.ZIP_DEFLATED)
                if thumb is not None:
                    zf.write(thumb, arcname=f"{prefix}.jpg", compress_type=zipfile.ZIP_DEFLATED)

                hashtags = _safe_json(clip.hashtags, [])
                tags_line = " ".join(str(t) for t in hashtags)
                post_text = (
                    f"{clip.headline}\n\n"
                    f"{clip.description}\n\n"
                    f"{tags_line}\n\n"
                    f"Clip potential (estimate): {clip.score:.1f}/100\n"
                )
                posting_sections.append(f"=== {prefix} ===\n{post_text}")
                zf.writestr(
                    f"{prefix}.txt",
                    post_text.encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
            if posting_sections:
                zf.writestr(
                    "posting.txt",
                    ("\n".join(posting_sections)).encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
    except Exception:
        os.close(tmp_fd)
        zip_path.unlink(missing_ok=True)
        raise

    os.close(tmp_fd)
    download_name = f"{safe_filename_slug(video.title, fallback='clips')}-clips.zip"
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=download_name,
        background=BackgroundTask(lambda: zip_path.unlink(missing_ok=True)),
    )


@router.post("/{video_id}/cleanup-source")
def cleanup_video_source(
    video_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> dict[str, int]:
    video = get_owned_video(engine, video_id, current_user.id)
    if video.status in ("waiting", "working"):
        raise http_error(
            409,
            "project_busy",
            "Wait until this project finishes before freeing space.",
        )
    root = videos_dir.resolve()
    vdir = (root / video.id).resolve()
    freed = 0
    if vdir.is_relative_to(root) and vdir.is_dir():
        for entry in list(vdir.iterdir()):
            if entry.is_file() and entry.name.startswith("source."):
                try:
                    freed += entry.stat().st_size
                    entry.unlink(missing_ok=True)
                except OSError:
                    continue
    return {"freed_bytes": freed}
