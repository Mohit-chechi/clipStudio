from __future__ import annotations

import subprocess
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

BLURRED_VERTICAL_FILTER = (
    "[0:v]split[a][b];"
    "[a]scale=1080:1920:force_original_aspect_ratio=increase,"
    "crop=1080:1920,boxblur=20:2[bg];"
    "[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p"
)


class RenderError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def detect_video_encoder(
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str:
    """Return `h264_nvenc` if it can actually encode on this machine, else `libx264`."""
    probe_cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=black:s=256x256:d=0.1",
        "-c:v",
        "h264_nvenc",
        "-f",
        "null",
        "-",
    ]
    try:
        res = runner(
            probe_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
    except FileNotFoundError:
        return "libx264"
    return "h264_nvenc" if res.returncode == 0 else "libx264"


@lru_cache(maxsize=1)
def get_video_encoder() -> str:
    """Cached result of `detect_video_encoder()` for this process."""
    return detect_video_encoder()


def video_encode_args(encoder: str | None = None) -> list[str]:
    chosen = encoder or get_video_encoder()
    if chosen == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"]


def audio_encode_args() -> list[str]:
    return ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def cut_clip(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Cut `[start, end]` from `work.mp4` with `-ss` before `-i`, `-t`, and re-encode."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(work_path),
        "-t",
        f"{duration:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-fps_mode",
        "cfr",
        "-r",
        "30",
        *video_encode_args(encoder),
        *audio_encode_args(),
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
            raise RenderError("cut_failed", "Could not cut this clip from the video.")
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return output_path


def render_blurred_vertical(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
    *,
    encoder: str | None = None,
) -> Path:
    """Render `[start, end]` as 1080x1920 with full frame centered over a blurred copy."""
    if not work_path.exists() or not work_path.is_file():
        raise RenderError("video_missing", "Working video file was not found.")
    if start < 0 or end <= start:
        raise RenderError("invalid_range", "Clip start and end times are not valid.")

    duration = end - start
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(work_path),
        "-t",
        f"{duration:.3f}",
        "-filter_complex",
        f"{BLURRED_VERTICAL_FILTER}[v]",
        "-map",
        "[v]",
        "-map",
        "0:a:0",
        *video_encode_args(encoder),
        *audio_encode_args(),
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
            raise RenderError(
                "render_failed",
                "Could not render the vertical clip.",
            )
        tmp_path.replace(output_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise RenderError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return output_path
