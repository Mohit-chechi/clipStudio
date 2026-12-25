from __future__ import annotations

import subprocess
from pathlib import Path


class TranscribeError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract_audio(work_path: Path, video_dir: Path) -> Path:
    """Extract mono 16 kHz PCM WAV audio (`audio.wav`) from `work.mp4`."""
    if not work_path.exists() or not work_path.is_file():
        raise TranscribeError("video_missing", "Working video file was not found.")

    audio_path = video_dir / "audio.wav"
    tmp_path = video_dir / "audio.tmp.wav"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(work_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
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
            raise TranscribeError(
                "audio_extract_failed",
                "Could not extract audio from this video.",
            )
        tmp_path.replace(audio_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise TranscribeError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return audio_path
