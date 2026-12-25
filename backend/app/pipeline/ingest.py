from __future__ import annotations

import re
import secrets
from pathlib import Path

from app.config import VIDEOS_DIR

VIDEO_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class IngestError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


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
