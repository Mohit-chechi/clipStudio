from __future__ import annotations

import json
import math
import shutil
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import get_uploads_dir, get_videos_dir, http_error, not_found
from app.auth import get_current_user
from app.db import get_engine
from app.models import Job, Upload, User, Video, new_id
from app.pipeline.ingest import (
    MAX_FILE_BYTES,
    IngestError,
    probe_media,
    validate_media_info,
)

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

CHUNK_SIZE_BYTES = 8 * 1024 * 1024  # 8 MB pieces (Milestone 9)
ALLOWED_VIDEO_EXTS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"})


class CreateUploadRequest(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=1)


class UploadStateResponse(BaseModel):
    id: str
    file_name: str
    size: int
    chunk_size: int
    total_chunks: int
    received_chunks: list[int]


class ChunkUploadedResponse(BaseModel):
    id: str
    chunk: int
    received_chunks: list[int]


class CompleteUploadRequest(BaseModel):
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


class CompleteUploadResponse(BaseModel):
    video_id: str
    job_id: str
    title: str
    duration: float
    status: str


def _safe_display_name(raw_name: str) -> str:
    # Strip any directory traversal components; never used for filesystem paths.
    name = raw_name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return name[:255] or "video.mp4"


def _safe_video_ext(file_name: str) -> str:
    ext = Path(file_name).suffix.lower()
    return ext if ext in ALLOWED_VIDEO_EXTS else ".mp4"


def _total_chunks(size: int) -> int:
    return max(1, math.ceil(size / CHUNK_SIZE_BYTES))


def _load_received(raw: str) -> list[int]:
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return sorted({int(x) for x in items if isinstance(x, int) and x >= 0})


def _get_owned_upload(engine: Engine, upload_id: str, user_id: str) -> Upload:
    with DBSession(engine) as db:
        row = db.exec(
            select(Upload).where(Upload.id == upload_id, Upload.user_id == user_id)
        ).first()
    if row is None:
        raise not_found("Upload was not found.")
    return row


def _to_state(row: Upload) -> UploadStateResponse:
    return UploadStateResponse(
        id=row.id,
        file_name=row.file_name,
        size=row.size,
        chunk_size=CHUNK_SIZE_BYTES,
        total_chunks=_total_chunks(row.size),
        received_chunks=_load_received(row.received_chunks),
    )


@router.post("", response_model=UploadStateResponse, status_code=201)
def create_upload(
    payload: CreateUploadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    uploads_dir: Annotated[Path, Depends(get_uploads_dir)],
) -> UploadStateResponse:
    if payload.size > MAX_FILE_BYTES:
        raise http_error(413, "file_too_large", "The file is larger than 4 GB.")

    display_name = _safe_display_name(payload.file_name)
    upload = Upload(
        user_id=current_user.id,
        file_name=display_name,
        size=payload.size,
        received_chunks="[]",
    )
    with DBSession(engine) as db:
        db.add(upload)
        db.commit()
        db.refresh(upload)

    (uploads_dir / upload.id).mkdir(parents=True, exist_ok=True)
    return _to_state(upload)


@router.get("/{upload_id}", response_model=UploadStateResponse)
def get_upload(
    upload_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> UploadStateResponse:
    upload = _get_owned_upload(engine, upload_id, current_user.id)
    return _to_state(upload)


@router.put("/{upload_id}/{chunk}", response_model=ChunkUploadedResponse)
async def upload_chunk(
    upload_id: str,
    chunk: int,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    uploads_dir: Annotated[Path, Depends(get_uploads_dir)],
) -> ChunkUploadedResponse:
    upload = _get_owned_upload(engine, upload_id, current_user.id)
    total = _total_chunks(upload.size)
    if chunk < 0 or chunk >= total:
        raise http_error(400, "invalid_chunk", "Upload piece number is out of range.")

    data = await request.body()
    if not data:
        raise http_error(400, "empty_chunk", "Upload piece is empty.")
    if len(data) > CHUNK_SIZE_BYTES:
        raise http_error(413, "chunk_too_large", "Each upload piece must be at most 8 MB.")

    chunk_dir = uploads_dir / upload.id
    chunk_dir.mkdir(parents=True, exist_ok=True)
    final_part = chunk_dir / f"part_{chunk:06d}"
    tmp_part = chunk_dir / f"part_{chunk:06d}.tmp"
    try:
        tmp_part.write_bytes(data)
        tmp_part.replace(final_part)
    except Exception:
        tmp_part.unlink(missing_ok=True)
        raise

    with DBSession(engine) as db:
        row = db.exec(
            select(Upload).where(Upload.id == upload_id, Upload.user_id == current_user.id)
        ).first()
        if row is None:
            raise not_found("Upload was not found.")
        received = sorted(set(_load_received(row.received_chunks)) | {chunk})
        row.received_chunks = json.dumps(received)
        db.add(row)
        db.commit()

    return ChunkUploadedResponse(id=upload_id, chunk=chunk, received_chunks=received)


@router.post("/{upload_id}/complete", response_model=CompleteUploadResponse, status_code=201)
def complete_upload(
    upload_id: str,
    payload: CompleteUploadRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
    uploads_dir: Annotated[Path, Depends(get_uploads_dir)],
    videos_dir: Annotated[Path, Depends(get_videos_dir)],
) -> CompleteUploadResponse:
    if not payload.rights_confirmed:
        raise http_error(
            400,
            "rights_required",
            "Confirm that this is your video or you have permission to use it.",
        )

    upload = _get_owned_upload(engine, upload_id, current_user.id)
    total = _total_chunks(upload.size)
    received = set(_load_received(upload.received_chunks))
    expected = set(range(total))
    if not expected.issubset(received):
        raise http_error(
            400,
            "incomplete_upload",
            "Some upload pieces are missing. Resume the upload and try again.",
        )

    chunk_dir = uploads_dir / upload.id
    video_id = new_id()
    video_dir = videos_dir / video_id
    ext = _safe_video_ext(upload.file_name)
    tmp_source = video_dir / f"source.tmp{ext}"
    source_path = video_dir / f"source{ext}"

    try:
        video_dir.mkdir(parents=True, exist_ok=True)
        written = 0
        with tmp_source.open("wb") as out_fh:
            for idx in range(total):
                part_path = chunk_dir / f"part_{idx:06d}"
                if not part_path.exists():
                    raise http_error(
                        400,
                        "incomplete_upload",
                        "Some upload pieces are missing. Resume the upload and try again.",
                    )
                with part_path.open("rb") as part_fh:
                    chunk_bytes = part_fh.read()
                written += len(chunk_bytes)
                out_fh.write(chunk_bytes)
        if written != upload.size:
            raise http_error(
                400,
                "size_mismatch",
                "The uploaded file size did not match. Please upload it again.",
            )
        tmp_source.replace(source_path)

        media_info = probe_media(source_path)
        validate_media_info(media_info)
        if payload.mode == "short" and media_info.duration > 90.5:
            raise http_error(
                400,
                "short_too_long",
                "Short videos must be 90 seconds or less.",
            )
    except IngestError as exc:
        shutil.rmtree(video_dir, ignore_errors=True)
        raise http_error(400, exc.code, str(exc)) from exc
    except Exception:
        shutil.rmtree(video_dir, ignore_errors=True)
        raise

    title = (payload.title or Path(upload.file_name).stem or "Untitled video").strip()[:300]
    with DBSession(engine) as db:
        video = Video(
            id=video_id,
            user_id=current_user.id,
            source_type="upload",
            title=title,
            duration=media_info.duration,
            status="waiting",
            clip_count=payload.clip_count,
            length_choice=payload.length_choice,
            style=payload.style,
            language=payload.language,
            mode=payload.mode,
            focus=payload.focus.strip(),
            video_type=payload.video_type,
            range_start=payload.range_start,
            range_end=payload.range_end,
            rights_confirmed=True,
        )
        job = Job(
            video_id=video_id,
            type="process_video",
            stage="get",
            status="queued",
            progress=0,
        )
        db.add(video)
        db.flush()
        db.add(job)
        db_upload = db.get(Upload, upload_id)
        if db_upload is not None:
            db.delete(db_upload)
        db.commit()
        job_id = job.id
        video_status = video.status

    shutil.rmtree(chunk_dir, ignore_errors=True)
    return CompleteUploadResponse(
        video_id=video_id,
        job_id=job_id,
        title=title,
        duration=media_info.duration,
        status=video_status,
    )
