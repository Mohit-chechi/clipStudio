from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app.config import DATA_DIR, VIDEOS_DIR

UPLOADS_DIR = DATA_DIR / "uploads"
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_STREAM_CHUNK_BYTES = 64 * 1024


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


def _iter_file_slice(path: Path, start: int, length: int) -> Iterator[bytes]:
    remaining = length
    with path.open("rb") as fh:
        fh.seek(start)
        while remaining > 0:
            chunk = fh.read(min(_STREAM_CHUNK_BYTES, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def serve_range_file(
    path: Path,
    request: Request,
    *,
    media_type: str,
    download_name: str | None = None,
) -> Response:
    """Stream a file with full HTTP byte-range (`206 Partial Content`) seeking support."""
    file_size = path.stat().st_size
    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-cache",
    }
    if download_name:
        headers["Content-Disposition"] = f'attachment; filename="{download_name}"'

    range_header = request.headers.get("range", "").strip()
    if not range_header:
        headers["Content-Length"] = str(file_size)
        return StreamingResponse(
            _iter_file_slice(path, 0, file_size),
            status_code=200,
            media_type=media_type,
            headers=headers,
        )

    match = _RANGE_RE.match(range_header)
    if not match or file_size == 0:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
        )

    raw_start, raw_end = match.group(1), match.group(2)
    if not raw_start and not raw_end:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
        )

    if not raw_start:
        suffix = int(raw_end)
        if suffix <= 0:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
            )
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(raw_start)
        end = file_size - 1 if not raw_end else min(int(raw_end), file_size - 1)

    if start >= file_size or start > end:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}", "Accept-Ranges": "bytes"},
        )

    length = end - start + 1
    headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
    headers["Content-Length"] = str(length)
    return StreamingResponse(
        _iter_file_slice(path, start, length),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )
