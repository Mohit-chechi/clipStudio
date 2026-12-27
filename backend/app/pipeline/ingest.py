from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from app.config import VIDEOS_DIR, settings

VIDEO_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
YOUTUBE_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
logger = logging.getLogger(__name__)
_PROGRESS_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)%")

MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024  # 4 GB
MAX_DURATION_SECONDS = 2 * 60 * 60  # 2 hours

YOUTUBE_FORMAT = (
    "bv*[height<=1080][ext=mp4][vcodec^=avc1][protocol^=http]+ba[ext=m4a][protocol^=http]/"
    "bv*[height<=1080][ext=mp4][protocol^=http]+ba[ext=m4a][protocol^=http]/"
    "bv*[height<=1080]+ba/b[height<=1080]"
)
YOUTUBE_FALLBACK_FORMATS = (
    YOUTUBE_FORMAT,
    "bv*[height<=720][ext=mp4][vcodec^=avc1][protocol^=http]+ba[ext=m4a][protocol^=http]/b[height<=1080]",
    "b[ext=mp4]/b",
)
WORK_VIDEO_FILTER = (
    "scale='if(gt(iw,ih),min(iw,1920),min(iw,1080))':"
    "'if(gt(iw,ih),min(ih,1080),min(ih,1920))':"
    "force_original_aspect_ratio=decrease,"
    "scale=trunc(iw/2)*2:trunc(ih/2)*2"
)
PREVIEW_VIDEO_FILTER = (
    "scale='if(gt(iw,ih),min(iw,1280),min(iw,720))':"
    "'if(gt(iw,ih),min(ih,720),min(ih,1280))':"
    "force_original_aspect_ratio=decrease,"
    "scale=trunc(iw/2)*2:trunc(ih/2)*2"
)

_ALLOWED_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"})
ALLOWED_YOUTUBE_HOSTS = frozenset(
    {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
)


class IngestError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    width: int
    height: int
    size_bytes: int
    has_video: bool
    has_audio: bool
    video_codec: str | None
    audio_codec: str | None
    source_path: Path
    fps: float | None = None


@dataclass(frozen=True)
class YouTubeInfo:
    url: str
    video_id: str
    title: str
    duration: float
    is_live: bool
    live_status: str | None
    channel: str | None


@dataclass(frozen=True)
class IngestResult:
    video_id: str
    video_dir: Path
    source_type: str
    title: str
    source_path: Path
    work_path: Path
    preview_path: Path
    duration: float
    width: int
    height: int
    fps: float | None


def generate_video_id() -> str:
    """Return a random 32-character lowercase hex id (never derived from user text)."""
    return secrets.token_hex(16)


def validate_video_id(video_id: str) -> str:
    """Ensure a video id is strictly a valid random hex id (blocks path traversal)."""
    if not isinstance(video_id, str) or not VIDEO_ID_PATTERN.fullmatch(video_id):
        raise IngestError("invalid_video_id", "Invalid video ID.")
    return video_id


def get_video_dir(video_id: str, base_dir: Path = VIDEOS_DIR) -> Path:
    """Return the resolved folder path for a video id inside `base_dir`."""
    safe_id = validate_video_id(video_id)
    resolved_base = base_dir.resolve()
    candidate = (resolved_base / safe_id).resolve()
    if not candidate.is_relative_to(resolved_base):
        raise IngestError("invalid_video_id", "Invalid video ID.")
    return candidate


def create_video_dir(
    video_id: str | None = None,
    base_dir: Path = VIDEOS_DIR,
) -> tuple[str, Path]:
    """Create a fresh folder `base_dir/<id>/` using a random id and return `(id, path)`."""
    safe_id = generate_video_id() if video_id is None else validate_video_id(video_id)
    target = get_video_dir(safe_id, base_dir=base_dir)
    target.mkdir(parents=True, exist_ok=False)
    return safe_id, target


def _safe_source_extension(path: Path) -> str:
    suffix = path.suffix.lower()
    return suffix if suffix in _ALLOWED_EXTENSIONS else ""


def _parse_float(raw: Any) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return value if value > 0 else 0.0


def _parse_fps(raw: Any) -> float | None:
    if not isinstance(raw, str) or not raw or raw == "0/0":
        return None
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            num, den = float(num_s), float(den_s)
        except ValueError:
            return None
        return round(num / den, 3) if den > 0 and num > 0 else None
    val = _parse_float(raw)
    return round(val, 3) if val > 0 else None


def probe_media(path: Path) -> MediaInfo:
    """Inspect a media file with `ffprobe` and return its key metadata."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_streams",
                "-show_format",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise IngestError(
            "ffprobe_missing",
            "Video inspection tool (ffprobe) is not installed.",
        ) from exc

    if result.returncode != 0:
        raise IngestError("invalid_video", "This file is not a valid video.")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise IngestError("invalid_video", "This file is not a valid video.") from exc

    streams: list[dict[str, Any]] = data.get("streams") or []
    fmt: dict[str, Any] = data.get("format") or {}

    video_stream = next(
        (s for s in streams if s.get("codec_type") == "video"),
        None,
    )
    audio_stream = next(
        (s for s in streams if s.get("codec_type") == "audio"),
        None,
    )

    duration = _parse_float(fmt.get("duration"))
    if duration == 0.0 and video_stream is not None:
        duration = _parse_float(video_stream.get("duration"))

    width = int(video_stream.get("width") or 0) if video_stream else 0
    height = int(video_stream.get("height") or 0) if video_stream else 0
    fps = (
        _parse_fps(video_stream.get("avg_frame_rate"))
        or _parse_fps(video_stream.get("r_frame_rate"))
        if video_stream
        else None
    )
    size_bytes = path.stat().st_size if path.exists() else 0

    return MediaInfo(
        duration=duration,
        width=width,
        height=height,
        size_bytes=size_bytes,
        has_video=video_stream is not None,
        has_audio=audio_stream is not None,
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        source_path=path,
        fps=fps,
    )


def validate_media_info(info: MediaInfo) -> None:
    """Check stream presence, file size, and duration limits."""
    if info.size_bytes <= 0:
        raise IngestError("invalid_video", "This file is not a valid video.")
    if info.size_bytes > MAX_FILE_BYTES:
        raise IngestError("file_too_large", "This file is larger than 4 GB.")
    if not info.has_video:
        raise IngestError("no_video", "This file has no video track.")
    if not info.has_audio:
        raise IngestError("no_audio", "This file has no sound.")
    if info.duration <= 0:
        raise IngestError("invalid_video", "This file is not a valid video.")
    if info.duration > MAX_DURATION_SECONDS:
        raise IngestError("video_too_long", "The video is longer than 2 hours.")


def ingest_local_file(
    source: Path,
    base_dir: Path = VIDEOS_DIR,
) -> tuple[str, Path, MediaInfo]:
    """Copy a local file into a new random video folder and validate it with ffprobe."""
    if not source.exists() or not source.is_file():
        raise IngestError("file_not_found", "This file could not be found.")

    size_bytes = source.stat().st_size
    if size_bytes <= 0:
        raise IngestError("invalid_video", "This file is not a valid video.")
    if size_bytes > MAX_FILE_BYTES:
        raise IngestError("file_too_large", "This file is larger than 4 GB.")

    video_id, video_dir = create_video_dir(base_dir=base_dir)
    dest = video_dir / f"source{_safe_source_extension(source)}"

    try:
        shutil.copyfile(source, dest)
        info = probe_media(dest)
        validate_media_info(info)
    except Exception:
        shutil.rmtree(video_dir, ignore_errors=True)
        raise

    return video_id, video_dir, info


def validate_youtube_url(
    raw_url: str,
    *,
    allow_youtube_links: bool | None = None,
) -> str:
    """Allow only HTTPS YouTube video links when `ALLOW_YOUTUBE_LINKS` is enabled.

    Returns a normalized single-video URL (`https://www.youtube.com/watch?v=<id>`).
    """
    enabled = (
        settings.allow_youtube_links
        if allow_youtube_links is None
        else allow_youtube_links
    )
    if not enabled:
        raise IngestError(
            "youtube_links_disabled",
            "YouTube links are turned off. Upload a video file instead.",
        )

    url = raw_url.strip() if isinstance(raw_url, str) else ""
    if not url or any(ch.isspace() for ch in url):
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a valid YouTube video link.",
        )

    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise IngestError(
            "invalid_youtube_url",
            "Only https:// YouTube links are allowed.",
        )

    if parsed.username is not None or parsed.password is not None:
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a valid YouTube video link.",
        )

    try:
        port = parsed.port
    except ValueError as exc:
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a valid YouTube video link.",
        ) from exc

    if port not in (None, 443):
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a valid YouTube video link.",
        )

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_YOUTUBE_HOSTS:
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a link from youtube.com or youtu.be.",
        )

    parts = [p for p in parsed.path.split("/") if p]
    yt_id: str | None = None

    if host == "youtu.be":
        if len(parts) == 1:
            yt_id = parts[0]
    elif parts == ["watch"]:
        values = parse_qs(parsed.query).get("v") or []
        if len(values) >= 1:
            yt_id = values[0]
    elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
        yt_id = parts[1]

    if not yt_id or not YOUTUBE_VIDEO_ID_PATTERN.fullmatch(yt_id):
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a link to a single YouTube video.",
        )

    return f"https://www.youtube.com/watch?v={yt_id}"


def _map_ytdlp_error(stderr: str) -> IngestError:
    text = (stderr or "").lower()
    logger.warning("yt-dlp failed: %s", (stderr or "")[-1500:])
    if "larger than max-filesize" in text:
        return IngestError("file_too_large", "This file is larger than 4 GB.")
    if any(
        hint in text
        for hint in (
            "sign in to confirm your age",
            "age-restricted",
            "age restricted",
            "inappropriate for some users",
        )
    ):
        return IngestError(
            "age_restricted",
            "Age-restricted videos cannot be downloaded. Upload the file instead.",
        )
    if any(
        hint in text
        for hint in (
            "live event will begin",
            "premieres in",
            "is currently live",
            "this live stream",
        )
    ):
        return IngestError("live_video", "Live videos are not supported yet.")
    if any(
        hint in text
        for hint in (
            "private video",
            "video unavailable",
            "unavailable",
            "has been removed",
            "does not exist",
            "members-only",
            "join this channel",
            "copyright",
        )
    ):
        return IngestError(
            "video_unavailable",
            "This video is private or unavailable.",
        )
    if "http error 403" in text:
        return IngestError(
            "youtube_forbidden",
            "YouTube blocked this download right now. Try again in a minute, or upload the video file instead.",
        )
    return IngestError(
        "youtube_fetch_failed",
        "Could not read this YouTube link. Check the link and try again.",
    )


def _is_retryable_ytdlp_error(stderr: str) -> bool:
    text = (stderr or "").lower()
    return any(
        hint in text
        for hint in (
            "http error 403",
            "http error 5",
            "timed out",
            "connection reset",
            "fragment not found",
        )
    )


def fetch_youtube_info(
    raw_url: str,
    *,
    allow_youtube_links: bool | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> YouTubeInfo:
    """Read title, duration, and live status from YouTube without downloading."""
    url = validate_youtube_url(raw_url, allow_youtube_links=allow_youtube_links)

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--no-playlist",
        "--no-warnings",
        "--",
        url,
    ]
    try:
        result = runner(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise IngestError(
            "youtube_timeout",
            "Reading this YouTube link took too long. Please try again.",
        ) from exc

    if result.returncode != 0:
        raise _map_ytdlp_error(result.stderr)

    try:
        data: dict[str, Any] = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise IngestError(
            "youtube_fetch_failed",
            "Could not read this YouTube link. Check the link and try again.",
        ) from exc

    if data.get("_type") == "playlist":
        raise IngestError(
            "invalid_youtube_url",
            "Please paste a link to a single YouTube video.",
        )

    is_live = bool(data.get("is_live"))
    live_status = data.get("live_status")
    if is_live or live_status in {"is_live", "is_upcoming"}:
        raise IngestError("live_video", "Live videos are not supported yet.")

    duration = _parse_float(data.get("duration"))
    if duration <= 0:
        raise IngestError(
            "youtube_fetch_failed",
            "Could not determine how long this video is.",
        )
    if duration > MAX_DURATION_SECONDS:
        raise IngestError("video_too_long", "The video is longer than 2 hours.")

    yt_id = str(data.get("id") or "")
    title = str(data.get("title") or "Untitled video").strip() or "Untitled video"
    channel_raw = data.get("channel") or data.get("uploader")
    channel = str(channel_raw).strip() if channel_raw else None

    return YouTubeInfo(
        url=url,
        video_id=yt_id,
        title=title,
        duration=duration,
        is_live=is_live,
        live_status=str(live_status) if live_status else None,
        channel=channel,
    )


def _find_downloaded_source(video_dir: Path) -> Path:
    preferred = video_dir / "source.mp4"
    if preferred.exists() and preferred.is_file():
        return preferred
    candidates = [
        p
        for p in sorted(video_dir.iterdir())
        if p.is_file()
        and p.stem == "source"
        and p.suffix.lower() not in {".part", ".ytdl", ".temp"}
    ]
    if not candidates:
        raise IngestError(
            "youtube_download_failed",
            "The YouTube video could not be saved. Please try again.",
        )
    return candidates[0]


def download_youtube_video(
    raw_url: str,
    *,
    base_dir: Path = VIDEOS_DIR,
    allow_youtube_links: bool | None = None,
    on_progress: Callable[[float], None] | None = None,
    info_runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    popen_factory: Callable[..., Any] = subprocess.Popen,
) -> tuple[str, Path, YouTubeInfo, MediaInfo]:
    """Validate, inspect, download (<=1080p MP4), and probe a YouTube video."""
    info = fetch_youtube_info(
        raw_url,
        allow_youtube_links=allow_youtube_links,
        runner=info_runner,
    )

    video_id, video_dir = create_video_dir(base_dir=base_dir)
    last_stderr = ""
    try:
        for attempt_idx, fmt in enumerate(YOUTUBE_FALLBACK_FORMATS):
            if attempt_idx > 0:
                for leftover in list(video_dir.iterdir()):
                    if leftover.is_file():
                        leftover.unlink(missing_ok=True)
                    elif leftover.is_dir():
                        shutil.rmtree(leftover, ignore_errors=True)

            cmd = [
                sys.executable,
                "-m",
                "yt_dlp",
                "--no-playlist",
                "--no-warnings",
                "--newline",
                "--progress-template",
                "download:%(progress._percent_str)s",
                "--format",
                fmt,
                "--merge-output-format",
                "mp4",
                "--max-filesize",
                "4G",
                "--output",
                str(video_dir / "source.%(ext)s"),
                "--",
                info.url,
            ]

            output_lines: list[str] = []
            with popen_factory(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
            ) as proc:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        stripped = line.strip()
                        if not stripped:
                            continue
                        match = _PROGRESS_PERCENT_RE.search(stripped)
                        if match and "ERROR:" not in stripped:
                            pct = max(0.0, min(100.0, float(match.group(1))))
                            if on_progress is not None:
                                on_progress(pct)
                        else:
                            output_lines.append(stripped)
                returncode = proc.wait()

            if returncode == 0:
                break

            last_stderr = "\n".join(output_lines)
            has_next = attempt_idx < len(YOUTUBE_FALLBACK_FORMATS) - 1
            if has_next and _is_retryable_ytdlp_error(last_stderr):
                logger.warning(
                    "yt-dlp attempt %d failed transiently; retrying with fallback format.",
                    attempt_idx + 1,
                )
                continue
            raise _map_ytdlp_error(last_stderr)
        else:
            raise _map_ytdlp_error(last_stderr)

        source_path = _find_downloaded_source(video_dir)
        media_info = probe_media(source_path)
        validate_media_info(media_info)
    except Exception:
        shutil.rmtree(video_dir, ignore_errors=True)
        raise

    return video_id, video_dir, info, media_info


def _transcode_video(
    input_path: Path,
    output_path: Path,
    *,
    video_filter: str,
    preset: str,
    crf: str,
    audio_bitrate: str,
    error_message: str,
) -> MediaInfo:
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-vf",
        video_filter,
        "-fps_mode",
        "cfr",
        "-r",
        "30",
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        crf,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        audio_bitrate,
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise IngestError("transcode_failed", error_message)
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise IngestError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return probe_media(output_path)


def make_working_copy(source_path: Path, video_dir: Path) -> MediaInfo:
    """Convert `source_path` to `video_dir/work.mp4` (H.264, AAC, CFR 30 fps, <=1080p)."""
    return _transcode_video(
        source_path,
        video_dir / "work.mp4",
        video_filter=WORK_VIDEO_FILTER,
        preset="fast",
        crf="20",
        audio_bitrate="192k",
        error_message="Could not prepare this video for clipping.",
    )


def make_preview_copy(work_path: Path, video_dir: Path) -> MediaInfo:
    """Create lightweight `video_dir/preview.mp4` (<=720p, H.264/AAC, `+faststart`)."""
    return _transcode_video(
        work_path,
        video_dir / "preview.mp4",
        video_filter=PREVIEW_VIDEO_FILTER,
        preset="veryfast",
        crf="28",
        audio_bitrate="96k",
        error_message="Could not create the browser preview video.",
    )


def _looks_like_url(target: str) -> bool:
    stripped = target.strip()
    lower = stripped.lower()
    if "://" in lower or lower.startswith(("javascript:", "//")):
        return True
    return not Path(stripped).exists() and lower.startswith(
        ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be")
    )


def ingest(
    target: str,
    *,
    base_dir: Path = VIDEOS_DIR,
    allow_youtube_links: bool | None = None,
    on_status: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> IngestResult:
    """Ingest a local file or YouTube link into `base_dir/<id>/` with work + preview copies."""
    cleaned = target.strip()
    if not cleaned:
        raise IngestError("invalid_input", "Please provide a video file or YouTube link.")

    if _looks_like_url(cleaned):
        if on_status:
            on_status("Checking and downloading YouTube video...")
        video_id, video_dir, yt_info, src_info = download_youtube_video(
            cleaned,
            base_dir=base_dir,
            allow_youtube_links=allow_youtube_links,
            on_progress=on_progress,
        )
        source_type = "youtube"
        title = yt_info.title
    else:
        src_path = Path(cleaned)
        if on_status:
            on_status("Copying and checking local video...")
        video_id, video_dir, src_info = ingest_local_file(src_path, base_dir=base_dir)
        source_type = "file"
        title = src_path.stem or "Untitled video"

    try:
        if on_status:
            on_status("Making working copy (work.mp4)...")
        work_info = make_working_copy(src_info.source_path, video_dir)

        if on_status:
            on_status("Making preview copy (preview.mp4)...")
        preview_info = make_preview_copy(work_info.source_path, video_dir)
    except Exception:
        shutil.rmtree(video_dir, ignore_errors=True)
        raise

    return IngestResult(
        video_id=video_id,
        video_dir=video_dir,
        source_type=source_type,
        title=title,
        source_path=src_info.source_path,
        work_path=work_info.source_path,
        preview_path=preview_info.source_path,
        duration=work_info.duration,
        width=work_info.width,
        height=work_info.height,
        fps=work_info.fps,
    )
