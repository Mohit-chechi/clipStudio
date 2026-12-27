from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.config import DATA_DIR, VIDEOS_DIR, SettingsError, settings
from app.db import get_engine, init_db
from app.models import Clip, Job, Post, User, Video, YouTubeAccount, utc_now_iso
from app.pipeline.audio import loud_seconds, mark_loud_sentence_ids, read_mono
from app.pipeline.captions import (
    CaptionPosition,
    CaptionStyle,
    hex_to_ass_color,
    wrap_headline,
    write_ass_captions,
    write_srt_captions,
)
from app.pipeline.crop import CropError, CropMode
from app.pipeline.ingest import (
    IngestError,
    download_youtube_video,
    make_preview_copy,
    make_working_copy,
    probe_media,
    validate_media_info,
)
from app.pipeline.render import (
    ASSETS_MUSIC_DIR,
    ASSETS_SFX_DIR,
    ColorLook,
    RenderError,
    apply_brand_logo,
    apply_raw_effects,
    burn_in_captions,
    denoise_audio,
    mix_audio_effects,
    normalize_loudness,
    render_dual_speaker_vertical,
    render_tracked_vertical,
    resolve_audio_asset,
)
from app.pipeline.select import (
    ClipCandidate,
    load_clips,
    overlap_ratio,
    save_clips,
    select_clips,
)
from app.pipeline.thumbnail import ThumbnailError, render_thumbnail, select_best_frames
from app.pipeline.tighten import is_filler_word, keep_intervals, new_time
from app.pipeline.transcribe import (
    TranscribeError,
    TranscriptResult,
    Word,
    build_sentences,
    load_transcript,
    transcribe_video,
)
from app.providers.llm_base import LENGTH_CHOICES, LLMProviderError, get_clip_provider
from app.providers.youtube import (
    YouTubeError,
    YouTubeOAuthClient,
    decrypt_token,
    encrypt_token,
)

PIPELINE_STAGES = ("get", "transcribe", "choose", "render", "thumbnails")
logger = logging.getLogger(__name__)
MAX_JOB_ATTEMPTS = 3
INTERRUPTED_JOB_ERROR = (
    "Processing was interrupted 3 times and stopped. Click Retry to try again."
)


@dataclass(frozen=True)
class RecoveryResult:
    requeued: int
    failed: int

CLAIM_NEXT_JOB_SQL = text(
    """
    UPDATE jobs
    SET status = 'running',
        attempts = attempts + 1,
        updated_at = :now
    WHERE status = 'queued'
      AND id = (
          SELECT id
          FROM jobs
          WHERE status = 'queued'
          ORDER BY updated_at ASC, rowid ASC
          LIMIT 1
      )
    RETURNING
        id,
        video_id,
        clip_id,
        post_id,
        type,
        stage,
        status,
        attempts,
        progress,
        error,
        updated_at
    """
)

USER_SAFE_ERRORS = (
    IngestError,
    TranscribeError,
    LLMProviderError,
    SettingsError,
    RenderError,
    CropError,
    ThumbnailError,
    YouTubeError,
)

JobHandler = Callable[[Engine, Job], None]


@dataclass
class WorkerDeps:
    """Injectable pipeline functions (defaults use all real ClipStudio modules)."""

    videos_dir: Path = VIDEOS_DIR
    download_youtube: Callable[..., Any] = download_youtube_video
    probe_media: Callable[..., Any] = probe_media
    validate_media_info: Callable[..., Any] = validate_media_info
    make_working_copy: Callable[..., Any] = make_working_copy
    make_preview_copy: Callable[..., Any] = make_preview_copy
    transcribe_video: Callable[..., Any] = transcribe_video
    load_transcript: Callable[[Path], Any] = load_transcript
    build_sentences: Callable[[Any], Any] = build_sentences
    get_clip_provider: Callable[[], Any] = get_clip_provider
    select_clips: Callable[..., Any] = select_clips
    save_clips: Callable[..., Any] = save_clips
    load_clips: Callable[[Path], Any] = load_clips
    render_tracked_vertical: Callable[..., Any] = render_tracked_vertical
    apply_raw_effects: Callable[..., Any] = apply_raw_effects
    apply_brand_logo: Callable[..., Any] = apply_brand_logo
    mix_audio_effects: Callable[..., Any] = mix_audio_effects
    denoise_audio: Callable[..., Any] = denoise_audio
    normalize_loudness: Callable[..., Any] = normalize_loudness
    render_dual_speaker_vertical: Callable[..., Any] = render_dual_speaker_vertical
    write_ass_captions: Callable[..., Any] = write_ass_captions
    burn_in_captions: Callable[..., Any] = burn_in_captions
    write_srt_captions: Callable[..., Any] = write_srt_captions
    select_best_frames: Callable[..., Any] = select_best_frames
    render_thumbnail: Callable[..., Any] = render_thumbnail
    youtube_client: Any = field(default_factory=YouTubeOAuthClient)
    stage_hook: Callable[[str, int], None] | None = field(default=None)


def claim_next_job(engine: Engine) -> Job | None:
    """Atomically claim the oldest queued job with a single UPDATE ... RETURNING."""
    now = utc_now_iso()
    with engine.begin() as conn:
        row = conn.execute(CLAIM_NEXT_JOB_SQL, {"now": now}).mappings().first()
    if row is None:
        return None
    return Job(
        id=str(row["id"]),
        video_id=str(row["video_id"]),
        clip_id=None if row["clip_id"] is None else str(row["clip_id"]),
        post_id=None if row["post_id"] is None else str(row["post_id"]),
        type=str(row["type"]),
        stage=str(row["stage"]),
        status=str(row["status"]),
        attempts=int(row["attempts"]),
        progress=int(row["progress"]),
        error=None if row["error"] is None else str(row["error"]),
        updated_at=str(row["updated_at"]),
    )


def recover_interrupted_jobs(
    engine: Engine,
    *,
    max_attempts: int = MAX_JOB_ATTEMPTS,
) -> RecoveryResult:
    """On startup, requeue interrupted `running` jobs (< max_attempts) or fail them."""
    now = utc_now_iso()
    requeued = 0
    failed = 0
    with DBSession(engine) as db:
        stuck = list(db.exec(select(Job).where(Job.status == "running")).all())
        for job in stuck:
            video = db.get(Video, job.video_id) if job.type == "process_video" else None
            if job.attempts < max_attempts:
                job.status = "queued"
                job.error = None
                job.updated_at = now
                if video is not None:
                    video.status = "waiting"
                    db.add(video)
                requeued += 1
            else:
                job.status = "failed"
                job.error = INTERRUPTED_JOB_ERROR
                job.updated_at = now
                if video is not None:
                    video.status = "failed"
                    db.add(video)
                failed += 1
            db.add(job)
        if stuck:
            db.commit()
    return RecoveryResult(requeued=requeued, failed=failed)


class JobCancelled(RuntimeError):
    """Raised internally when the user cancels a running job."""


def update_job_progress(
    engine: Engine,
    job_id: str,
    stage: str,
    progress: int,
    *,
    video_id: str | None = None,
    video_status: str | None = None,
) -> bool:
    """Persist stage name and clamped progress (0..100). Returns False if cancelled."""
    pct = max(0, min(100, progress))
    now = utc_now_iso()
    with DBSession(engine) as db:
        job = db.get(Job, job_id)
        if job is None:
            return True
        if job.status == "cancelled":
            return False
        job.stage = stage
        job.progress = pct
        job.updated_at = now
        db.add(job)
        if video_id is not None and video_status is not None:
            video = db.get(Video, video_id)
            if video is not None:
                video.status = video_status
                db.add(video)
        db.commit()
    return True


def mark_job_done(
    engine: Engine,
    job_id: str,
    *,
    stage: str = "done",
    video_id: str | None = None,
    video_status: str | None = None,
) -> None:
    now = utc_now_iso()
    with DBSession(engine) as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status = "done"
            job.stage = stage
            job.progress = 100
            job.error = None
            job.updated_at = now
            db.add(job)
        if video_id is not None and video_status is not None:
            video = db.get(Video, video_id)
            if video is not None:
                video.status = video_status
                db.add(video)
        db.commit()


def mark_job_failed(
    engine: Engine,
    job_id: str,
    message: str,
    *,
    video_id: str | None = None,
) -> None:
    now = utc_now_iso()
    with DBSession(engine) as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.status = "failed"
            job.error = message
            job.updated_at = now
            db.add(job)
        if video_id is not None:
            video = db.get(Video, video_id)
            if video is not None:
                video.status = "failed"
                db.add(video)
        db.commit()


class _StageReporter:
    """Debounces repeated progress writes so SQLite only receives actual changes."""

    def __init__(self, engine: Engine, job_id: str, video_id: str, hook: Callable[[str, int], None] | None) -> None:
        self._engine = engine
        self._job_id = job_id
        self._video_id = video_id
        self._hook = hook
        self._last_stage: str | None = None
        self._last_pct: int = -1

    def report(self, stage: str, progress: float, *, video_status: str | None = None) -> None:
        pct = max(0, min(100, round(progress)))
        if stage == self._last_stage and pct == self._last_pct and video_status is None:
            return
        self._last_stage = stage
        self._last_pct = pct
        keep_going = update_job_progress(
            self._engine,
            self._job_id,
            stage,
            pct,
            video_id=self._video_id,
            video_status=video_status,
        )
        if not keep_going:
            raise JobCancelled("Job cancelled by user.")
        if self._hook is not None:
            self._hook(stage, pct)


def _find_source_file(video_dir: Path) -> Path | None:
    if not video_dir.exists():
        return None
    for child in sorted(video_dir.iterdir()):
        if child.is_file() and child.stem == "source":
            return child
    return None


def _rel_video_path(path: Path, videos_dir: Path) -> str:
    return path.resolve().relative_to(videos_dir.resolve()).as_posix()


def _nonempty_file(path: Path) -> bool:
    return path.exists() and path.is_file() and path.stat().st_size > 0


def _cleanup_stale_temp_files(video_dir: Path) -> None:
    """Remove leftover `*.tmp.*` files created by an interrupted earlier run."""
    if not video_dir.exists():
        return
    for candidate in video_dir.rglob("*.tmp.*"):
        if candidate.is_file():
            candidate.unlink(missing_ok=True)


def process_video_job(
    engine: Engine,
    job: Job,
    *,
    deps: WorkerDeps | None = None,
) -> None:
    """Run all 5 stages (`get`, `transcribe`, `choose`, `render`, `thumbnails`), skipping done ones."""
    d = deps or WorkerDeps()
    reporter = _StageReporter(engine, job.id, job.video_id, d.stage_hook)

    with DBSession(engine) as db:
        video = db.get(Video, job.video_id)
        if video is None:
            raise IngestError("video_missing", "This project no longer exists.")
        source_type = video.source_type
        source_url = video.source_url
        title = video.title
        duration = float(video.duration) if video.duration is not None else 0.0
        clip_count = video.clip_count
        length_choice = video.length_choice
        default_style: CaptionStyle = video.style  # type: ignore[assignment]
        language = None if video.language == "auto" else video.language
        mode = video.mode or "long"
        focus = (video.focus or "").strip()
        video_type = video.video_type or "auto"
        range_start = video.range_start
        range_end = video.range_end
        owner = db.get(User, video.user_id)
        brand_color = owner.brand_color if owner is not None else ""
        brand_logo_rel = owner.brand_logo_path if owner is not None else None
        custom_words = (owner.custom_words or "").strip() if owner is not None else ""

    video_dir = d.videos_dir / job.video_id
    video_dir.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_temp_files(video_dir)
    work_path = video_dir / "work.mp4"
    preview_path = video_dir / "preview.mp4"
    transcript_path = video_dir / "transcript.json"
    clips_json_path = video_dir / "clips.json"

    # Stage 1: get (0 -> 100); skip finished artifacts on retry.
    reporter.report("get", 0, video_status="working")
    if _nonempty_file(work_path) and _nonempty_file(preview_path):
        if duration <= 0.0:
            duration = float(getattr(d.probe_media(work_path), "duration", 0.0))
    else:
        existing_source = _find_source_file(video_dir)
        media_info: Any = None
        if not _nonempty_file(work_path):
            if existing_source is None:
                if source_type == "youtube":
                    if not source_url:
                        raise IngestError(
                            "missing_url",
                            "No YouTube link was saved for this project.",
                        )
                    dl_root = video_dir / "_dl"
                    dl_root.mkdir(parents=True, exist_ok=True)
                    try:
                        _dl_id, _dl_dir, yt_info, media_info = d.download_youtube(
                            source_url,
                            base_dir=dl_root,
                            on_progress=lambda pct: reporter.report("get", pct * 0.7),
                        )
                        dl_source = Path(media_info.source_path)
                        if not dl_source.is_file():
                            raise IngestError(
                                "youtube_download_failed",
                                "The YouTube video could not be saved. Please try again.",
                            )
                        existing_source = video_dir / f"source{dl_source.suffix or '.mp4'}"
                        if existing_source.is_dir():
                            shutil.rmtree(existing_source)
                        shutil.move(str(dl_source), str(existing_source))
                        if yt_info and getattr(yt_info, "title", ""):
                            title = str(yt_info.title)
                    finally:
                        shutil.rmtree(dl_root, ignore_errors=True)
                else:
                    raise IngestError("source_missing", "Uploaded video file was not found.")
            else:
                media_info = d.probe_media(existing_source)
                d.validate_media_info(media_info)
                reporter.report("get", 25)
            work_info = d.make_working_copy(existing_source, video_dir)
            duration = float(
                getattr(work_info, "duration", None)
                or getattr(media_info, "duration", 0.0)
            )
        elif duration <= 0.0:
            duration = float(getattr(d.probe_media(work_path), "duration", 0.0))

        reporter.report("get", 75)
        if not _nonempty_file(preview_path):
            d.make_preview_copy(work_path, video_dir)

    if mode == "short" and duration > 90.5:
        raise IngestError(
            "short_too_long",
            "Short videos must be 90 seconds or less.",
        )

    with DBSession(engine) as db:
        video = db.get(Video, job.video_id)
        if video is not None:
            video.title = title
            video.duration = duration
            db.add(video)
            db.commit()
    reporter.report("get", 100)

    # Stage 2: transcribe (0 -> 100); reuse valid transcript.json on retry.
    reporter.report("transcribe", 0)
    transcript: TranscriptResult | None = None
    if _nonempty_file(transcript_path):
        try:
            loaded_words = d.load_transcript(transcript_path)
            if loaded_words:
                transcript = TranscriptResult(
                    transcript_path=transcript_path,
                    words=loaded_words,
                    sentences=d.build_sentences(loaded_words),
                    duration=duration,
                    elapsed_seconds=0.0,
                )
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            transcript = None

    if transcript is None:
        transcribe_kwargs: dict[str, Any] = {}
        if language != "en":
            transcribe_kwargs["language"] = language
        if mode == "short":
            transcribe_kwargs["min_words"] = 5
        if custom_words:
            transcribe_kwargs["hotwords"] = custom_words
        transcript = d.transcribe_video(
            video_dir,
            on_progress=lambda pct: reporter.report("transcribe", pct),
            **transcribe_kwargs,
        )
    reporter.report("transcribe", 100)

    # Stage 3: choose (0 -> 100); reuse existing DB Clip rows or clips.json on retry.
    reporter.report("choose", 0)
    with DBSession(engine) as db:
        existing_clips = list(
            db.exec(
                select(Clip)
                .where(Clip.video_id == job.video_id)
                .order_by(Clip.score.desc())
            ).all()
        )

    if existing_clips:
        clip_rows = existing_clips
    else:
        candidates = None
        if _nonempty_file(clips_json_path):
            try:
                candidates = d.load_clips(clips_json_path)
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                candidates = None

        if candidates is None:
            provider = d.get_clip_provider()
            if provider.name in ("gemini", "ollama"):
                settings.require_for(provider.name)
            if mode == "short":
                end_sec = round(max(1.0, duration), 3)
                picked: list[Any] = []
                try:
                    picked = list(
                        provider.propose_clips(
                            transcript.sentences,
                            1,
                            (max(1, int(end_sec) - 2), max(5, int(end_sec) + 2)),
                        )
                    )
                except Exception:
                    logger.warning("Short-mode AI metadata failed; using video title fallback.", exc_info=True)
                    picked = []
                if picked:
                    p0 = picked[0]
                    headline = str(getattr(p0, "headline", "") or title)[:45]
                    desc = str(getattr(p0, "description", "") or title)
                    tags = list(getattr(p0, "hashtags", []) or ["#shorts", "#clips", "#video"])[:3]
                    hook = int(getattr(p0, "hook", 75))
                    engagement = int(getattr(p0, "engagement", 75))
                    reason = str(getattr(p0, "reason", "") or "Full short video polished.")
                else:
                    headline = title[:45]
                    desc = title
                    tags = ["#shorts", "#clips", "#video"]
                    hook = 75
                    engagement = 75
                    reason = "Full short video polished with vertical framing and captions."
                candidates = [
                    ClipCandidate(
                        start=0.0,
                        end=end_sec,
                        headline=headline,
                        reason=reason,
                        description=desc,
                        hashtags=tags,
                        hook=hook,
                        engagement=engagement,
                        start_sentence=0,
                        end_sentence=max(0, len(transcript.sentences) - 1),
                        score=round(0.40 * hook + 0.35 * 75.0 + 0.25 * engagement, 2),
                        pacing=75.0,
                    )
                ]
            else:
                length_range = LENGTH_CHOICES.get(length_choice, LENGTH_CHOICES["medium"])
                filtered_sentences = _filter_sentences_by_range(
                    transcript.sentences, range_start, range_end
                )
                loud_ids = _detect_loud_ids(video_dir, filtered_sentences)
                select_kwargs: dict[str, Any] = {
                    "count": clip_count,
                    "length": length_range,
                    "video_duration": duration,
                }
                if focus:
                    select_kwargs["focus"] = focus
                if video_type != "auto":
                    select_kwargs["video_type"] = video_type
                if loud_ids:
                    select_kwargs["loud_ids"] = loud_ids
                candidates = d.select_clips(
                    transcript.words,
                    filtered_sentences,
                    provider,
                    **select_kwargs,
                )
            reporter.report("choose", 60)
            d.save_clips(video_dir, candidates)

        with DBSession(engine) as db:
            clip_rows = [
                Clip(
                    video_id=job.video_id,
                    start=c.start,
                    end=c.end,
                    headline=c.headline,
                    reason=c.reason,
                    description=c.description,
                    hashtags=json.dumps(c.hashtags, ensure_ascii=False),
                    hook=round(c.hook),
                    pacing=round(c.pacing, 2),
                    engagement=round(c.engagement),
                    score=round(c.score, 2),
                    style=default_style,
                    caption_position="lower",
                    crop_mode="auto",
                    crop_x=0.5,
                )
                for c in candidates
            ]
            db.add_all(clip_rows)
            db.commit()
            clip_rows = list(
                db.exec(
                    select(Clip)
                    .where(Clip.video_id == job.video_id)
                    .order_by(Clip.score.desc())
                ).all()
            )
    reporter.report("choose", 100)

    if not clip_rows:
        reporter.report("render", 100)
        reporter.report("thumbnails", 100)
        mark_job_done(engine, job.id, stage="done", video_id=job.video_id, video_status="ready")
        return

    total_clips = len(clip_rows)

    # Stage 4: render (0 -> 100); skip clips whose MP4 + SRT already finished.
    reporter.report("render", 0)
    raw_paths: dict[str, Path] = {}
    for idx, clip in enumerate(clip_rows, start=1):
        clip_dir = video_dir / "clips" / clip.id
        clip_dir.mkdir(parents=True, exist_ok=True)
        raw_path = clip_dir / "raw.mp4"
        ass_path = clip_dir / "captions.ass"
        final_mp4 = clip_dir / "clip.mp4"
        srt_path = clip_dir / "captions.srt"

        if not (_nonempty_file(final_mp4) and _nonempty_file(srt_path)):
            crop_mode: CropMode = clip.crop_mode  # type: ignore[assignment]
            style: CaptionStyle = clip.style  # type: ignore[assignment]
            position: CaptionPosition = clip.caption_position  # type: ignore[assignment]
            color_look: ColorLook = clip.color_look  # type: ignore[assignment]
            punch_in = bool(clip.punch_in)
            tighten_on = bool(clip.tighten)
            progress_bar_on = bool(clip.progress_bar)

            if not _nonempty_file(raw_path):
                if crop_mode == "dual":
                    d.render_dual_speaker_vertical(work_path, clip.start, clip.end, raw_path)
                else:
                    d.render_tracked_vertical(
                        work_path,
                        clip.start,
                        clip.end,
                        raw_path,
                        crop_mode=crop_mode,
                        crop_x=clip.crop_x,
                    )
            fx_path, eff_words, eff_start, eff_end = _apply_clip_effects_and_timing(
                raw_path,
                clip_dir / "raw_fx.mp4",
                transcript.words,
                clip.start,
                clip.end,
                color_look=color_look,
                punch_in=punch_in,
                tighten_on=tighten_on,
                deps=d,
            )
            try:
                ass_kwargs: dict[str, Any] = {
                    "style": style,
                    "caption_position": position,
                    "headline": clip.headline,
                }
                brand_ass_color = hex_to_ass_color(brand_color)
                if brand_ass_color:
                    ass_kwargs["highlight_color"] = brand_ass_color
                if bool(clip.highlight_important):
                    try:
                        hl = json.loads(clip.highlight_words or "[]")
                        if isinstance(hl, list) and hl:
                            ass_kwargs["highlight_word_indices"] = {int(i) for i in hl}
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                d.write_ass_captions(
                    eff_words,
                    eff_start,
                    eff_end,
                    ass_path,
                    **ass_kwargs,
                )
                burn_kwargs: dict[str, Any] = {}
                if progress_bar_on:
                    burn_kwargs["progress_bar"] = True
                    burn_kwargs["clip_duration"] = max(0.5, eff_end - eff_start)
                d.burn_in_captions(fx_path, ass_path, final_mp4, **burn_kwargs)
                _apply_post_render_brand_and_audio(
                    final_mp4,
                    brand_logo_rel=brand_logo_rel,
                    sfx_name=clip.sfx,
                    music_name=clip.music,
                    denoise=bool(clip.denoise),
                    even_loudness=bool(clip.even_loudness),
                    deps=d,
                )
                d.write_srt_captions(eff_words, eff_start, eff_end, srt_path)
            finally:
                if fx_path != raw_path:
                    fx_path.unlink(missing_ok=True)
            raw_paths[clip.id] = raw_path
        elif _nonempty_file(raw_path):
            raw_paths[clip.id] = raw_path

        with DBSession(engine) as db:
            db_clip = db.get(Clip, clip.id)
            if db_clip is not None:
                db_clip.file_path = _rel_video_path(final_mp4, d.videos_dir)
                db_clip.srt_path = _rel_video_path(srt_path, d.videos_dir)
                db.add(db_clip)
                db.commit()

        reporter.report("render", (idx / total_clips) * 100)

    # Stage 5: thumbnails (0 -> 100); skip clips whose thumbnail & frame already exist.
    reporter.report("thumbnails", 0)
    for idx, clip in enumerate(clip_rows, start=1):
        clip_dir = video_dir / "clips" / clip.id
        thumb_path = clip_dir / "thumbnail.jpg"
        first_frame = clip_dir / "frames" / "frame_1.jpg"
        if _nonempty_file(thumb_path) and _nonempty_file(first_frame):
            chosen_name = clip.thumb_choice or first_frame.name
        else:
            raw_path = raw_paths.get(clip.id) or (clip_dir / "clip.mp4")
            frame_cands = d.select_best_frames(raw_path, clip_dir / "frames", keep=3)
            headline_lines = wrap_headline(clip.headline)
            line1 = headline_lines[0] if headline_lines else clip.headline
            line2 = headline_lines[1] if len(headline_lines) > 1 else ""
            d.render_thumbnail(
                frame_cands[0].path,
                thumb_path,
                line1=line1,
                line2=line2,
                position="top",
            )
            chosen_name = frame_cands[0].path.name

        if clip.id in raw_paths:
            raw_paths[clip.id].unlink(missing_ok=True)

        with DBSession(engine) as db:
            db_clip = db.get(Clip, clip.id)
            if db_clip is not None:
                db_clip.thumb_path = _rel_video_path(thumb_path, d.videos_dir)
                db_clip.thumb_choice = chosen_name
                db.add(db_clip)
                db.commit()

        reporter.report("thumbnails", (idx / total_clips) * 100)

    mark_job_done(engine, job.id, stage="done", video_id=job.video_id, video_status="ready")


def _apply_caption_edits(words: list[Word], raw_edits: str) -> list[Word]:
    """Return a copy of `words` with editor text overrides (transcript.json untouched)."""
    try:
        edits = json.loads(raw_edits)
    except (TypeError, json.JSONDecodeError):
        return words
    if not isinstance(edits, dict) or not edits:
        return words
    return [
        Word(
            i=w.i,
            start=w.start,
            end=w.end,
            text=str(edits.get(str(w.i), w.text)),
            probability=w.probability,
        )
        for w in words
    ]


def _refresh_thumbnail(
    engine: Engine,
    clip_id: str,
    raw_path: Path,
    clip_dir: Path,
    d: WorkerDeps,
) -> None:
    """Make new thumbnail frames from the re-rendered clip, keeping the user's text.

    A thumbnail problem must never fail the re-render, so errors are only logged.
    """
    with DBSession(engine) as db:
        clip = db.get(Clip, clip_id)
        if clip is None:
            return
        headline = clip.headline
        chosen_name = clip.thumb_choice
        saved_text = clip.thumb_text

    try:
        # raw_path has no captions burned in, so the frames are clean.
        frames = d.select_best_frames(raw_path, clip_dir / "frames", keep=3)
        if not frames:
            return
        names = [frame.path.name for frame in frames]
        if chosen_name not in names:
            chosen_name = names[0]
        try:
            options = json.loads(saved_text or "{}")
        except json.JSONDecodeError:
            options = {}
        if not options.get("line1"):
            lines = wrap_headline(headline)
            options = {
                "line1": lines[0] if lines else headline,
                "line2": lines[1] if len(lines) > 1 else "",
                "position": "top",
            }
        thumb_path = clip_dir / "thumbnail.jpg"
        d.render_thumbnail(clip_dir / "frames" / chosen_name, thumb_path, **options)
    except Exception:
        logger.warning("Could not refresh the thumbnail for clip %s", clip_id, exc_info=True)
        return

    with DBSession(engine) as db:
        db_clip = db.get(Clip, clip_id)
        if db_clip is not None:
            db_clip.thumb_path = _rel_video_path(thumb_path, d.videos_dir)
            db_clip.thumb_choice = chosen_name
            db.add(db_clip)
            db.commit()


def _apply_clip_effects_and_timing(
    raw_path: Path,
    fx_path: Path,
    words: list[Word],
    start: float,
    end: float,
    *,
    color_look: ColorLook,
    punch_in: bool,
    tighten_on: bool,
    deps: WorkerDeps,
) -> tuple[Path, list[Word], float, float]:
    """Run optional pause tightening, punch-in zoom, and color look before captions."""
    tighten_ranges: list[tuple[float, float]] | None = None
    eff_words = words
    eff_start = start
    eff_end = end

    if tighten_on:
        rel_words = [
            Word(
                i=w.i,
                start=max(0.0, w.start - start),
                end=max(0.0, w.end - start),
                text=w.text,
                probability=w.probability,
            )
            for w in words
            if w.start >= start and w.end <= end
        ]
        intervals = keep_intervals(rel_words, drop_fillers=True)
        if intervals:
            tighten_ranges = intervals
            eff_words = [
                Word(
                    i=w.i,
                    start=new_time(w.start, intervals),
                    end=new_time(w.end, intervals),
                    text=w.text,
                    probability=w.probability,
                )
                for w in rel_words
                if not is_filler_word(w.text)
            ]
            eff_start = 0.0
            eff_end = round(sum(b - a for a, b in intervals), 3)

    if tighten_ranges or punch_in or color_look != "none":
        out = deps.apply_raw_effects(
            raw_path,
            fx_path,
            color_look=color_look,
            punch_in=punch_in,
            tighten_ranges=tighten_ranges,
        )
        return Path(out), eff_words, eff_start, eff_end
    return raw_path, eff_words, eff_start, eff_end


def _apply_post_render_brand_and_audio(
    final_mp4: Path,
    *,
    brand_logo_rel: str | None,
    sfx_name: str,
    music_name: str,
    denoise: bool = False,
    even_loudness: bool = True,
    deps: WorkerDeps,
) -> None:
    """Apply optional brand logo (`E12`) and SFX/music audio mix (`E7`/`E9`) in place."""
    if brand_logo_rel:
        brand_root = (DATA_DIR / "brand").resolve()
        logo_path = (brand_root / brand_logo_rel).resolve()
        if logo_path.is_relative_to(brand_root) and logo_path.is_file():
            tmp_logo = final_mp4.with_name(f"{final_mp4.stem}.brand.mp4")
            try:
                deps.apply_brand_logo(final_mp4, logo_path, tmp_logo)
                tmp_logo.replace(final_mp4)
            finally:
                tmp_logo.unlink(missing_ok=True)

    sfx_path = resolve_audio_asset(ASSETS_SFX_DIR, sfx_name)
    music_path = resolve_audio_asset(ASSETS_MUSIC_DIR, music_name)
    if sfx_path is not None or music_path is not None:
        tmp_audio = final_mp4.with_name(f"{final_mp4.stem}.audio.mp4")
        try:
            deps.mix_audio_effects(final_mp4, tmp_audio, sfx_path=sfx_path, music_path=music_path)
            tmp_audio.replace(final_mp4)
        finally:
            tmp_audio.unlink(missing_ok=True)

    if denoise:
        tmp_denoise = final_mp4.with_name(f"{final_mp4.stem}.denoise.mp4")
        try:
            deps.denoise_audio(final_mp4, tmp_denoise)
            tmp_denoise.replace(final_mp4)
        finally:
            tmp_denoise.unlink(missing_ok=True)

    if even_loudness:
        tmp_norm = final_mp4.with_name(f"{final_mp4.stem}.norm.mp4")
        try:
            deps.normalize_loudness(final_mp4, tmp_norm)
            tmp_norm.replace(final_mp4)
        finally:
            tmp_norm.unlink(missing_ok=True)


def render_clip_job(
    engine: Engine,
    job: Job,
    *,
    deps: WorkerDeps | None = None,
) -> None:
    """Re-render one edited clip safely, keeping the previous MP4 if rendering fails."""
    if not job.clip_id:
        raise RenderError("missing_clip", "No clip ID was provided for re-rendering.")
    d = deps or WorkerDeps()
    reporter = _StageReporter(engine, job.id, job.video_id, d.stage_hook)

    with DBSession(engine) as db:
        clip = db.get(Clip, job.clip_id)
        if clip is None or clip.video_id != job.video_id:
            raise RenderError("clip_missing", "Clip was not found.")
        start = clip.start
        end = clip.end
        headline = clip.headline
        style: CaptionStyle = clip.style  # type: ignore[assignment]
        position: CaptionPosition = clip.caption_position  # type: ignore[assignment]
        crop_mode: CropMode = clip.crop_mode  # type: ignore[assignment]
        crop_x = clip.crop_x
        color_look: ColorLook = clip.color_look  # type: ignore[assignment]
        punch_in = bool(clip.punch_in)
        tighten_on = bool(clip.tighten)
        progress_bar_on = bool(clip.progress_bar)
        sfx_name = clip.sfx or "none"
        music_name = clip.music or "none"
        denoise = bool(clip.denoise)
        even_loudness = bool(clip.even_loudness)
        highlight_important = bool(clip.highlight_important)
        raw_highlight_words = clip.highlight_words or "[]"
        raw_edits = clip.caption_edits
        video = db.get(Video, job.video_id)
        owner = db.get(User, video.user_id) if video is not None else None
        brand_color = owner.brand_color if owner is not None else ""
        brand_logo_rel = owner.brand_logo_path if owner is not None else None

    video_dir = d.videos_dir / job.video_id
    work_path = video_dir / "work.mp4"
    transcript_path = video_dir / "transcript.json"
    clip_dir = video_dir / "clips" / job.clip_id
    clip_dir.mkdir(parents=True, exist_ok=True)

    reporter.report("render", 0)
    words = _apply_caption_edits(d.load_transcript(transcript_path), raw_edits)
    raw_path = clip_dir / "raw_rerender.mp4"
    fx_path_candidate = clip_dir / "raw_rerender_fx.mp4"
    fx_path: Path | None = None
    ass_path = clip_dir / "captions.ass"
    srt_path = clip_dir / "captions.srt"
    final_mp4 = clip_dir / "clip.mp4"
    try:
        if crop_mode == "dual":
            d.render_dual_speaker_vertical(work_path, start, end, raw_path)
        else:
            d.render_tracked_vertical(
                work_path, start, end, raw_path, crop_mode=crop_mode, crop_x=crop_x
            )
        reporter.report("render", 40)
        fx_path, eff_words, eff_start, eff_end = _apply_clip_effects_and_timing(
            raw_path,
            fx_path_candidate,
            words,
            start,
            end,
            color_look=color_look,
            punch_in=punch_in,
            tighten_on=tighten_on,
            deps=d,
        )
        reporter.report("render", 60)
        ass_kwargs: dict[str, Any] = {
            "style": style,
            "caption_position": position,
            "headline": headline,
        }
        brand_ass_color = hex_to_ass_color(brand_color)
        if brand_ass_color:
            ass_kwargs["highlight_color"] = brand_ass_color
        if highlight_important:
            try:
                hl = json.loads(raw_highlight_words)
                if isinstance(hl, list) and hl:
                    ass_kwargs["highlight_word_indices"] = {int(i) for i in hl}
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        d.write_ass_captions(
            eff_words,
            eff_start,
            eff_end,
            ass_path,
            **ass_kwargs,
        )
        burn_kwargs: dict[str, Any] = {}
        if progress_bar_on:
            burn_kwargs["progress_bar"] = True
            burn_kwargs["clip_duration"] = max(0.5, eff_end - eff_start)
        # burn_in_captions writes to clip.tmp.mp4 and replaces clip.mp4 only on success.
        d.burn_in_captions(fx_path, ass_path, final_mp4, **burn_kwargs)
        _apply_post_render_brand_and_audio(
            final_mp4,
            brand_logo_rel=brand_logo_rel,
            sfx_name=sfx_name,
            music_name=music_name,
            denoise=denoise,
            even_loudness=even_loudness,
            deps=d,
        )
        d.write_srt_captions(eff_words, eff_start, eff_end, srt_path)
        _refresh_thumbnail(engine, job.clip_id, fx_path, clip_dir, d)
    finally:
        raw_path.unlink(missing_ok=True)
        if fx_path is not None and fx_path != raw_path:
            fx_path.unlink(missing_ok=True)

    with DBSession(engine) as db:
        db_clip = db.get(Clip, job.clip_id)
        if db_clip is not None:
            db_clip.file_path = _rel_video_path(final_mp4, d.videos_dir)
            db_clip.srt_path = _rel_video_path(srt_path, d.videos_dir)
            db_clip.version += 1
            db.add(db_clip)
            db.commit()
    reporter.report("render", 100)


def _ensure_valid_access_token(
    engine: Engine,
    *,
    user_id: str,
    token_expires_at: str | None,
    encrypted_access_token: str,
    encrypted_refresh_token: str,
    yt_client: Any,
) -> str:
    settings.require_for("youtube_oauth")
    token_key = settings.token_key.strip()
    expired = True
    if token_expires_at:
        try:
            exp = datetime.fromisoformat(token_expires_at)
            expired = (exp - datetime.now(UTC)).total_seconds() < 60
        except ValueError:
            expired = True
    if not expired and encrypted_access_token:
        return decrypt_token(encrypted_access_token, token_key)
    if not encrypted_refresh_token:
        raise YouTubeError("invalid_grant", "Reconnect YouTube")

    refresh_token = decrypt_token(encrypted_refresh_token, token_key)
    refreshed = yt_client.refresh_access_token(
        refresh_token=refresh_token,
        client_id=settings.google_client_id.strip(),
        client_secret=settings.google_client_secret.strip(),
    )
    with DBSession(engine) as db:
        db_acct = db.get(YouTubeAccount, user_id)
        if db_acct is not None:
            db_acct.encrypted_access_token = encrypt_token(refreshed.access_token, token_key)
            if refreshed.refresh_token:
                db_acct.encrypted_refresh_token = encrypt_token(refreshed.refresh_token, token_key)
            db_acct.token_expires_at = refreshed.expires_at
            db.add(db_acct)
            db.commit()
    return refreshed.access_token


def publish_post_job(
    engine: Engine,
    job: Job,
    *,
    deps: WorkerDeps | None = None,
) -> None:
    """Upload a scheduled clip to YouTube as private + publishAt UTC (resumable)."""
    d = deps or WorkerDeps()
    with DBSession(engine) as db:
        query = select(Post).where(
            Post.clip_id == job.clip_id,
            Post.status.in_(("draft", "uploading", "failed")),  # type: ignore[attr-defined]
        )
        if job.post_id:
            query = query.where(Post.id == job.post_id)
        post = db.exec(query).first() if job.clip_id else None
        if job.post_id and post is None:
            return  # that post was cancelled, deleted or already uploaded
        if post is None:
            # Also check if a post for this clip already has a YouTube ID (no double posts).
            if job.clip_id:
                existing = db.exec(
                    select(Post).where(Post.clip_id == job.clip_id, Post.youtube_id.is_not(None))  # type: ignore[union-attr]
                ).first()
                if existing is not None:
                    return
            raise YouTubeError("post_missing", "Scheduled post was not found.")
        if post.youtube_id:
            return
        clip = db.get(Clip, post.clip_id)
        if clip is None or not clip.file_path:
            raise YouTubeError("clip_missing", "Rendered clip file is not ready yet.")
        account = db.get(YouTubeAccount, post.user_id)
        if account is None:
            post.status = "failed"
            post.error = "Reconnect YouTube"
            db.add(post)
            db.commit()
            raise YouTubeError("reconnect_required", "Reconnect YouTube")
        target_post_id = post.id
        title = post.title
        description = post.description
        made_for_kids = post.made_for_kids
        publish_at = post.publish_at
        saved_upload_url = post.upload_url
        clip_rel_path = clip.file_path
        acct_user_id = account.user_id
        acct_expires_at = account.token_expires_at
        acct_enc_access = account.encrypted_access_token
        acct_enc_refresh = account.encrypted_refresh_token
        post.status = "uploading"
        post.error = None
        db.add(post)
        db.commit()

    root = d.videos_dir.resolve()
    file_path = (root / clip_rel_path).resolve()
    if not file_path.is_relative_to(root) or not file_path.exists():
        with DBSession(engine) as db:
            p = db.get(Post, target_post_id)
            if p is not None:
                p.status = "failed"
                p.error = "Rendered clip file was not found."
                db.add(p)
                db.commit()
        raise YouTubeError("clip_missing", "Rendered clip file was not found.")

    try:
        access_token = _ensure_valid_access_token(
            engine,
            user_id=acct_user_id,
            token_expires_at=acct_expires_at,
            encrypted_access_token=acct_enc_access,
            encrypted_refresh_token=acct_enc_refresh,
            yt_client=d.youtube_client,
        )
        upload_url = saved_upload_url
        if not upload_url:
            upload_url = d.youtube_client.start_resumable_upload(
                access_token=access_token,
                file_size=file_path.stat().st_size,
                title=title,
                description=description,
                made_for_kids=made_for_kids,
                publish_at_utc=publish_at,
            )
            with DBSession(engine) as db:
                p = db.get(Post, target_post_id)
                if p is not None:
                    p.upload_url = upload_url
                    db.add(p)
                    db.commit()

        youtube_id = d.youtube_client.upload_file_resumable(
            upload_url=upload_url,
            file_path=file_path,
        )
    except (YouTubeError, SettingsError) as exc:
        with DBSession(engine) as db:
            p = db.get(Post, target_post_id)
            if p is not None:
                p.status = "failed"
                p.error = (
                    "Reconnect YouTube"
                    if isinstance(exc, YouTubeError) and exc.code == "invalid_grant"
                    else str(exc)
                )
                db.add(p)
                db.commit()
        raise

    with DBSession(engine) as db:
        p = db.get(Post, target_post_id)
        if p is not None:
            p.youtube_id = youtube_id
            p.status = "scheduled" if p.publish_at else "private"  # uploads are always private
            p.error = None
            db.add(p)
            db.commit()


def check_scheduled_posts(
    engine: Engine,
    *,
    yt_client: Any | None = None,
    now_utc: datetime | None = None,
) -> int:
    """Check due scheduled posts on YouTube and mark them posted or failed."""
    client = yt_client or YouTubeOAuthClient()
    cutoff = now_utc or datetime.now(UTC)
    updated = 0
    with DBSession(engine) as db:
        scheduled = list(
            db.exec(
                select(Post).where(
                    Post.status == "scheduled",
                    Post.youtube_id.is_not(None),  # type: ignore[union-attr]
                )
            ).all()
        )
        due: list[tuple[str, str, str]] = []
        for post in scheduled:
            if not post.publish_at or not post.youtube_id:
                continue
            try:
                pub_dt = datetime.fromisoformat(post.publish_at).astimezone(UTC)
            except ValueError:
                continue
            if pub_dt <= cutoff:
                due.append((post.id, post.user_id, post.youtube_id))

    for post_id, user_id, youtube_id in due:
        with DBSession(engine) as db:
            acct = db.get(YouTubeAccount, user_id)
            if acct is None:
                p = db.get(Post, post_id)
                if p is not None:
                    p.error = "Reconnect YouTube"
                    db.add(p)
                    db.commit()
                    updated += 1
                continue
            acct_data = (
                acct.user_id,
                acct.token_expires_at,
                acct.encrypted_access_token,
                acct.encrypted_refresh_token,
            )

        try:
            access_token = _ensure_valid_access_token(
                engine,
                user_id=acct_data[0],
                token_expires_at=acct_data[1],
                encrypted_access_token=acct_data[2],
                encrypted_refresh_token=acct_data[3],
                yt_client=client,
            )
            status = client.get_video_status(
                access_token=access_token,
                youtube_id=youtube_id,
            )
        except (YouTubeError, SettingsError) as exc:
            with DBSession(engine) as db:
                p = db.get(Post, post_id)
                if p is not None:
                    p.error = (
                        "Reconnect YouTube"
                        if isinstance(exc, YouTubeError) and exc.code == "invalid_grant"
                        else str(exc)
                    )
                    db.add(p)
                    db.commit()
                    updated += 1
            continue

        privacy = str(status.get("privacyStatus") or "")
        upload_status = str(status.get("uploadStatus") or "")
        with DBSession(engine) as db:
            p = db.get(Post, post_id)
            if p is None:
                continue
            if privacy == "public":
                p.status = "posted"
                p.error = None
                db.add(p)
                db.commit()
                updated += 1
            elif upload_status in ("failed", "rejected", "deleted"):
                p.status = "failed"
                reason = status.get("failureReason") or status.get("rejectionReason")
                p.error = (
                    f"YouTube could not publish this video ({reason})."
                    if reason
                    else "YouTube could not publish this video."
                )
                db.add(p)
                db.commit()
                updated += 1

    return updated


def _filter_sentences_by_range(
    sentences: Sequence[Any],
    range_start: float | None,
    range_end: float | None,
) -> list[Any]:
    if range_start is None and range_end is None:
        return list(sentences)
    lo = float(range_start) if range_start is not None else 0.0
    hi = float(range_end) if range_end is not None else float("inf")
    picked = [s for s in sentences if s.end >= lo and s.start <= hi]
    return picked or list(sentences)


def _detect_loud_ids(video_dir: Path, sentences: Sequence[Any]) -> set[int]:
    media = video_dir / "audio.wav"
    if not media.is_file():
        media = video_dir / "work.mp4"
    if not media.is_file() or not sentences:
        return set()
    try:
        samples = read_mono(media)
        return mark_loud_sentence_ids(sentences, loud_seconds(samples))
    except (OSError, subprocess.SubprocessError, ValueError):
        logger.debug("Skipping loud-moment detection for %s", media, exc_info=True)
        return set()


def more_clips_job(
    engine: Engine,
    job: Job,
    *,
    deps: WorkerDeps | None = None,
) -> None:
    """Find and render additional non-overlapping clips using the saved transcript (`C4`)."""
    d = deps or WorkerDeps()
    reporter = _StageReporter(engine, job.id, job.video_id, d.stage_hook)

    with DBSession(engine) as db:
        video = db.get(Video, job.video_id)
        if video is None:
            raise IngestError("video_missing", "This project no longer exists.")
        duration = float(video.duration or 0.0)
        clip_count = video.clip_count
        length_choice = video.length_choice
        default_style: CaptionStyle = video.style  # type: ignore[assignment]
        focus = (video.focus or "").strip()
        video_type = video.video_type or "auto"
        range_start = video.range_start
        range_end = video.range_end
        existing = list(db.exec(select(Clip).where(Clip.video_id == video.id)).all())

    video_dir = d.videos_dir / job.video_id
    transcript_path = video_dir / "transcript.json"
    if not transcript_path.is_file():
        raise IngestError("transcript_missing", "Transcript is missing for this project.")

    reporter.report("choose", 10)
    words = d.load_transcript(transcript_path)
    sentences = _filter_sentences_by_range(d.build_sentences(words), range_start, range_end)
    loud_ids = _detect_loud_ids(video_dir, sentences)
    provider = d.get_clip_provider()
    if provider.name in ("gemini", "ollama"):
        settings.require_for(provider.name)

    length_range = LENGTH_CHOICES.get(length_choice, LENGTH_CHOICES["medium"])
    select_kwargs: dict[str, Any] = {
        "count": clip_count,
        "length": length_range,
        "video_duration": duration or None,
    }
    if focus:
        select_kwargs["focus"] = focus
    if video_type != "auto":
        select_kwargs["video_type"] = video_type
    if loud_ids:
        select_kwargs["loud_ids"] = loud_ids

    candidates = d.select_clips(words, sentences, provider, **select_kwargs)
    fresh = [
        c
        for c in candidates
        if not any(overlap_ratio(c.start, c.end, ex.start, ex.end) > 0.30 for ex in existing)
    ]
    reporter.report("choose", 100)
    if not fresh:
        return

    with DBSession(engine) as db:
        new_rows = [
            Clip(
                video_id=job.video_id,
                start=c.start,
                end=c.end,
                headline=c.headline,
                reason=c.reason,
                description=c.description,
                hashtags=json.dumps(c.hashtags, ensure_ascii=False),
                hook=round(c.hook),
                pacing=round(c.pacing, 2),
                engagement=round(c.engagement),
                score=round(c.score, 2),
                style=default_style,
                caption_position="lower",
                crop_mode="auto",
                crop_x=0.5,
            )
            for c in fresh
        ]
        db.add_all(new_rows)
        db.commit()
        new_ids = [row.id for row in new_rows]

    for idx, cid in enumerate(new_ids):
        sub_job = Job(video_id=job.video_id, clip_id=cid, type="render_clip")
        render_clip_job(engine, sub_job, deps=d)
        reporter.report("render", ((idx + 1) / len(new_ids)) * 100)


def default_job_handler(
    engine: Engine,
    job: Job,
    *,
    deps: WorkerDeps | None = None,
) -> None:
    if job.type == "process_video":
        process_video_job(engine, job, deps=deps)
        return
    if job.type == "more_clips":
        more_clips_job(engine, job, deps=deps)
        return
    if job.type == "render_clip":
        render_clip_job(engine, job, deps=deps)
        return
    if job.type == "publish_post":
        publish_post_job(engine, job, deps=deps)
        return
    raise RuntimeError(f"Job type '{job.type}' is not supported yet.")


def run_once(
    engine: Engine,
    handler: JobHandler | None = None,
    *,
    deps: WorkerDeps | None = None,
) -> bool:
    """Claim and run at most one queued job. Returns True if a job was processed."""
    job = claim_next_job(engine)
    if job is None:
        return False

    runner = handler or (lambda eng, item: default_job_handler(eng, item, deps=deps))
    video_id_for_status = job.video_id if job.type == "process_video" else None
    try:
        runner(engine, job)
        mark_job_done(
            engine,
            job.id,
            video_id=video_id_for_status,
            video_status="ready" if video_id_for_status else None,
        )
    except JobCancelled:
        # Keep the job's `cancelled` status and video's `failed` status intact.
        return True
    except USER_SAFE_ERRORS as exc:
        mark_job_failed(engine, job.id, str(exc), video_id=video_id_for_status)
    except Exception as exc:  # noqa: BLE001 - isolate single-job failures in worker loop
        mark_job_failed(
            engine,
            job.id,
            str(exc) or "The job failed unexpectedly.",
            video_id=video_id_for_status,
        )
    return True


_INBOX_EXTS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"})


def scan_inbox_folder(
    engine: Engine,
    inbox_dir: Path,
    videos_dir: Path,
    *,
    seen: dict[str, tuple[int, float]],
    now: float | None = None,
    min_stable_seconds: float = 30.0,
) -> int:
    """Watch `data/inbox` and queue stable video files for the first account (`P4`)."""
    if not inbox_dir.exists() or not inbox_dir.is_dir():
        return 0
    current_time = time.monotonic() if now is None else now
    with DBSession(engine) as db:
        owner = db.exec(select(User)).first()
    if owner is None:
        return 0

    queued = 0
    active_names: set[str] = set()
    for entry in sorted(inbox_dir.iterdir()):
        if not entry.is_file() or entry.suffix.lower() not in _INBOX_EXTS:
            continue
        active_names.add(entry.name)
        try:
            size = entry.stat().st_size
        except OSError:
            continue
        prev = seen.get(entry.name)
        if prev is None or prev[0] != size:
            seen[entry.name] = (size, current_time)
            continue
        if (current_time - prev[1]) < min_stable_seconds:
            continue

        seen.pop(entry.name, None)
        try:
            info = probe_media(entry)
            validate_media_info(info)
        except IngestError:
            failed_dir = inbox_dir / "failed"
            failed_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(entry), str(failed_dir / entry.name))
            continue

        video = Video(
            user_id=owner.id,
            source_type="upload",
            title=entry.stem[:300] or "Inbox video",
            duration=info.duration,
            status="waiting",
            rights_confirmed=True,
            language="auto",
        )
        with DBSession(engine) as db:
            db.add(video)
            db.flush()
            target_dir = videos_dir / video.id
            target_dir.mkdir(parents=True, exist_ok=True)
            dest = target_dir / f"source{entry.suffix.lower()}"
            shutil.move(str(entry), str(dest))
            job = Job(
                video_id=video.id,
                type="process_video",
                stage="get",
                status="queued",
                progress=0,
            )
            db.add(job)
            db.commit()
            queued += 1

    for stale in [k for k in seen if k not in active_names]:
        seen.pop(stale, None)
    return queued


def run_worker_loop(
    engine: Engine | None = None,
    *,
    handler: JobHandler | None = None,
    deps: WorkerDeps | None = None,
    poll_interval: float = 1.0,
    stop_event: threading.Event | None = None,
    max_jobs: int | None = None,
) -> int:
    """Poll the database queue one job at a time until stopped or `max_jobs` reached."""
    target = engine or init_db(get_engine())
    recover_interrupted_jobs(target)
    processed = 0
    last_post_check = 0.0
    last_inbox_check = 0.0
    inbox_seen: dict[str, tuple[int, float]] = {}
    inbox_dir = DATA_DIR / "inbox"
    try:
        while stop_event is None or not stop_event.is_set():
            did_work = run_once(target, handler=handler, deps=deps)
            if did_work:
                processed += 1
                if max_jobs is not None and processed >= max_jobs:
                    break
                continue
            now_mono = time.monotonic()
            if handler is None and (now_mono - last_inbox_check) >= 10.0:
                last_inbox_check = now_mono
                try:
                    scan_inbox_folder(
                        target,
                        inbox_dir,
                        (deps.videos_dir if deps else VIDEOS_DIR),
                        seen=inbox_seen,
                        now=now_mono,
                    )
                except Exception:
                    logger.warning("Inbox folder scan failed.", exc_info=True)
            if handler is None and (now_mono - last_post_check) >= 60.0:
                last_post_check = now_mono
                try:
                    check_scheduled_posts(target, yt_client=(deps.youtube_client if deps else None))
                except Exception:
                    logger.warning("Scheduled YouTube status check failed.", exc_info=True)
            if stop_event is not None:
                stop_event.wait(poll_interval)
            else:
                time.sleep(poll_interval)
    except KeyboardInterrupt:
        pass
    return processed


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.worker",
        description="ClipStudio background job worker",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Seconds to wait between empty queue checks",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process at most one queued job and exit",
    )
    args = parser.parse_args()
    engine = init_db(get_engine())
    recovery = recover_interrupted_jobs(engine)
    if recovery.requeued or recovery.failed:
        print(
            f"Recovered interrupted jobs: {recovery.requeued} requeued, "
            f"{recovery.failed} marked failed.",
            flush=True,
        )
    if args.once:
        worked = run_once(engine)
        print("Processed 1 job." if worked else "Queue is empty.", flush=True)
        return 0
    print("ClipStudio worker started. Press Ctrl+C to stop.", flush=True)
    run_worker_loop(engine, poll_interval=max(0.1, args.poll_interval))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
