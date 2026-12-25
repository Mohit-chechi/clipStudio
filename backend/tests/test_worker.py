from __future__ import annotations

import threading
from pathlib import Path

from sqlmodel import Session as DBSession

from app.db import create_db_engine, init_db
from app.models import Job, User, Video
from app.worker import CLAIM_NEXT_JOB_SQL, claim_next_job, run_once, run_worker_loop


def _seed_jobs(db_path: Path, count: int) -> list[str]:
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="worker_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="Queue Test",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            job_ids: list[str] = []
            for idx in range(count):
                job = Job(
                    video_id=video.id,
                    type="process_video",
                    status="queued",
                    updated_at=f"2026-12-26T00:00:0{idx}+00:00",
                )
                db.add(job)
                db.flush()
                job_ids.append(job.id)
            db.commit()
        return job_ids
    finally:
        engine.dispose()


def test_claim_next_job_uses_update_returning_in_fifo_order(tmp_path: Path) -> None:
    sql_text = str(CLAIM_NEXT_JOB_SQL).upper()
    assert "UPDATE JOBS" in sql_text
    assert "RETURNING" in sql_text

    db_path = tmp_path / "app.db"
    ids = _seed_jobs(db_path, 2)
    engine = create_db_engine(db_path)
    try:
        first = claim_next_job(engine)
        assert first is not None
        assert first.id == ids[0]
        assert first.status == "running"
        assert first.attempts == 1

        second = claim_next_job(engine)
        assert second is not None
        assert second.id == ids[1]
        assert second.status == "running"
        assert second.attempts == 1

        assert claim_next_job(engine) is None
    finally:
        engine.dispose()


def test_concurrent_claims_never_assign_same_job_twice(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    ids = _seed_jobs(db_path, 6)
    claimed: list[str] = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def _worker() -> None:
        eng = create_db_engine(db_path)
        try:
            barrier.wait()
            while True:
                job = claim_next_job(eng)
                if job is None:
                    break
                with lock:
                    claimed.append(job.id)
        finally:
            eng.dispose()

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert sorted(claimed) == sorted(ids)
    assert len(claimed) == len(set(claimed)) == 6


def test_run_once_and_worker_loop_update_status(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    ids = _seed_jobs(db_path, 2)
    engine = create_db_engine(db_path)
    try:
        seen: list[str] = []

        def _handler(_eng, job: Job) -> None:
            seen.append(job.id)
            if job.id == ids[1]:
                raise RuntimeError("Boom!")

        assert run_once(engine, handler=_handler) is True
        processed = run_worker_loop(
            engine,
            handler=_handler,
            poll_interval=0.05,
            max_jobs=1,
        )
        assert processed == 1
        assert run_once(engine, handler=_handler) is False
        assert seen == ids

        with DBSession(engine) as db:
            j0 = db.get(Job, ids[0])
            j1 = db.get(Job, ids[1])
            assert j0 is not None and j0.status == "done" and j0.progress == 100
            assert j1 is not None and j1.status == "failed" and j1.error == "Boom!"
    finally:
        engine.dispose()
