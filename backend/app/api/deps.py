from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from app.config import DATA_DIR, VIDEOS_DIR

UPLOADS_DIR = DATA_DIR / "uploads"


def get_videos_dir() -> Path:
    return VIDEOS_DIR


def get_uploads_dir() -> Path:
    return UPLOADS_DIR


def http_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error": {"code": code, "message": message}},
    )


def not_found(message: str = "Not found.") -> HTTPException:
    return http_error(404, "not_found", message)
