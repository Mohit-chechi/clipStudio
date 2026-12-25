from __future__ import annotations

import argparse
import threading
import time
from collections.abc import Callable

from sqlalchemy import Engine, text
from sqlmodel import Session as DBSession

from app.db import get_engine, init_db
from app.models import Job, utc_now_iso

CLAIM_NEXT_JOB_SQL = text(
    """
    UPDATE jobs
    SET status = 'running',
        attempts = attempts + 1,
        updated_at = :now
    WHERE status = 'queued'
      AND id = (
          SELECT id
          FROM jobs
          WHERE status = 'queued'
          ORDER BY updated_at ASC, rowid ASC
          LIMIT 1
      )
    RETURNING
        id,
        video_id,
        clip_id,
        type,
        stage,
        status,
        attempts,
        progress,
        error,
        updated_at
    """
)

JobHandler = Callable[[Engine, Job], None]


def claim_next_job(engine: Engine) -> Job | None:
    """Atomically claim the oldest queued job with a single UPDATE ... RETURNING."""
    now = utc_now_iso()
    with engine.begin() as conn:
        row = conn.execute(CLAIM_NEXT_JOB_SQL, {"now": now}).mappings().first()
    if row is None:
        return None
    return Job(
        id=str(row["id"]),
        video_id=str(row["video_id"]),
        clip_id=None if row["clip_id"] is None else str(row["clip_id"]),
        type=str(row["type"]),
        stage=str(row["stage"]),
        status=str(row["status"]),
        attempts=int(row["attempts"]),
        progress=int(row["progress"]),
        error=None if row["error"] is None else str(row["error"]),
        updated_at=str(row["updated_at"]),
    )


def mark_job_done(engine: Engine, job_id: str, *, stage: str = "done") -> None:
    with DBSession(engine) as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.status = "done"
        job.stage = stage
        job.progress = 100
        job.error = None
        job.updated_at = utc_now_iso()
        db.add(job)
        db.commit()


def mark_job_failed(engine: Engine, job_id: str, message: str) -> None:
    with DBSession(engine) as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.status = "failed"
        job.error = message
        job.updated_at = utc_now_iso()
        db.add(job)
        db.commit()


def _unimplemented_handler(_engine: Engine, job: Job) -> None:
    raise RuntimeError(
        f"Job type '{job.type}' runner is not wired up yet (added in Step 7.3)."
    )


def run_once(engine: Engine, handler: JobHandler | None = None) -> bool:
    """Claim and run at most one queued job. Returns True if a job was processed."""
    job = claim_next_job(engine)
    if job is None:
        return False

    runner = handler or _unimplemented_handler
    try:
        runner(engine, job)
        mark_job_done(engine, job.id)
    except Exception as exc:  # noqa: BLE001 - isolate single-job failures in worker loop
        mark_job_failed(engine, job.id, str(exc) or "The job failed unexpectedly.")
    return True


def run_worker_loop(
    engine: Engine | None = None,
    *,
    handler: JobHandler | None = None,
    poll_interval: float = 1.0,
    stop_event: threading.Event | None = None,
    max_jobs: int | None = None,
) -> int:
    """Poll the database queue one job at a time until stopped or `max_jobs` reached."""
    target = engine or init_db(get_engine())
    processed = 0
    try:
        while stop_event is None or not stop_event.is_set():
            did_work = run_once(target, handler=handler)
            if did_work:
                processed += 1
                if max_jobs is not None and processed >= max_jobs:
                    break
                continue
            if stop_event is not None:
                stop_event.wait(poll_interval)
            else:
                time.sleep(poll_interval)
    except KeyboardInterrupt:
        pass
    return processed


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.worker",
        description="ClipStudio background job worker",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=1.0,
        help="Seconds to wait between empty queue checks",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process at most one queued job and exit",
    )
    args = parser.parse_args()
    engine = init_db(get_engine())
    if args.once:
        worked = run_once(engine)
        print("Processed 1 job." if worked else "Queue is empty.", flush=True)
        return 0
    print("ClipStudio worker started. Press Ctrl+C to stop.", flush=True)
    run_worker_loop(engine, poll_interval=max(0.1, args.poll_interval))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
