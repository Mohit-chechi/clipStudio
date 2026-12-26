from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import Engine
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import not_found
from app.api.videos import _serialize_job
from app.auth import get_current_user
from app.db import get_engine
from app.models import Job, User, Video

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}")
def get_job(
    job_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> dict[str, Any]:
    with DBSession(engine) as db:
        job = db.exec(
            select(Job)
            .join(Video, Job.video_id == Video.id)
            .where(Job.id == job_id, Video.user_id == current_user.id)
        ).first()
        if job is None:
            raise not_found("Job was not found.")
        return {"job": _serialize_job(job)}
