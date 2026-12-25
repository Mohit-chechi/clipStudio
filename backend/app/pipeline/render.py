from __future__ import annotations

import subprocess
from pathlib import Path


class RenderError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def cut_clip(
    work_path: Path,
    start: float,
    end: float,
    output_path: Path,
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
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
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
