from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

from sqlmodel import Session as DBSession
from sqlmodel import select

from app.db import create_db_engine, init_db
from app.models import Clip, Job, User, Video
from app.pipeline.select import ClipCandidate
from app.pipeline.transcribe import Sentence, TranscriptResult, Word
from app.providers.llm_base import FakeClipProvider
from app.worker import (
    CLAIM_NEXT_JOB_SQL,
    INTERRUPTED_JOB_ERROR,
    PIPELINE_STAGES,
    WorkerDeps,
    claim_next_job,
    recover_interrupted_jobs,
    run_once,
    run_worker_loop,
)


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


def test_process_video_job_runs_all_five_stages_with_progress(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    videos_dir = tmp_path / "videos"
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="stage_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="Stage Test",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            job = Job(video_id=video.id, type="process_video", status="queued")
            db.add(job)
            db.commit()
            video_id = video.id
            job_id = job.id

        vdir = videos_dir / video_id
        vdir.mkdir(parents=True)
        (vdir / "source.mp4").write_bytes(b"src")

        events: list[tuple[str, int]] = []
        words = [Word(i=0, start=0.1, end=0.5, text="Hello", probability=0.95)]
        sentences = [
            Sentence(id=0, start=0.1, end=0.5, text="Hello", start_word_i=0, end_word_i=0)
        ]

        def _fake_make_work(_src: Path, out_dir: Path) -> SimpleNamespace:
            (out_dir / "work.mp4").write_bytes(b"work")
            return SimpleNamespace(duration=40.0)

        def _fake_make_prev(_work: Path, out_dir: Path) -> SimpleNamespace:
            (out_dir / "preview.mp4").write_bytes(b"prev")
            return SimpleNamespace(duration=40.0)

        def _fake_transcribe(out_dir: Path, on_progress=None) -> TranscriptResult:
            if on_progress is not None:
                on_progress(50.0)
                on_progress(100.0)
            tp = out_dir / "transcript.json"
            tp.write_text('{"words": []}', encoding="utf-8")
            return TranscriptResult(
                transcript_path=tp,
                words=words,
                sentences=sentences,
                duration=40.0,
                elapsed_seconds=0.1,
            )

        def _fake_select(*_args, **_kwargs) -> list[ClipCandidate]:
            return [
                ClipCandidate(
                    start=0.0,
                    end=35.0,
                    headline="Hook line one and two",
                    reason="Strong start.",
                    description="Short desc.",
                    hashtags=["#a", "#b", "#c"],
                    hook=88,
                    engagement=82,
                    start_sentence=0,
                    end_sentence=0,
                    score=85.5,
                    pacing=84.0,
                    wpm=165.0,
                    wpm_score=100.0,
                    pause_score=60.0,
                )
            ]

        def _write_bytes(_a, _b, _c, out: Path, **_kw) -> Path:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"x")
            return out

        def _fake_frames(_raw: Path, fdir: Path, keep: int = 3):
            fdir.mkdir(parents=True, exist_ok=True)
            cands = []
            for idx in range(1, keep + 1):
                p = fdir / f"frame_{idx}.jpg"
                p.write_bytes(b"jpg")
                cands.append(SimpleNamespace(path=p))
            return cands

        def _fake_thumb(_frame: Path, out: Path, **_kw) -> Path:
            out.write_bytes(b"thumb")
            return out

        deps = WorkerDeps(
            videos_dir=videos_dir,
            probe_media=lambda _p: SimpleNamespace(duration=40.0),
            validate_media_info=lambda _i: None,
            make_working_copy=_fake_make_work,
            make_preview_copy=_fake_make_prev,
            transcribe_video=_fake_transcribe,
            get_clip_provider=lambda: FakeClipProvider(),
            select_clips=_fake_select,
            render_tracked_vertical=_write_bytes,
            write_ass_captions=lambda _w, _s, _e, out, **_kw: out.write_text("ass", encoding="utf-8") and out,
            burn_in_captions=lambda _i, _a, out: out.write_bytes(b"mp4") and out,
            normalize_loudness=lambda _src, out: out.write_bytes(b"norm") and out,
            write_srt_captions=lambda _w, _s, _e, out: out.write_text("srt", encoding="utf-8") and out,
            select_best_frames=_fake_frames,
            render_thumbnail=_fake_thumb,
            stage_hook=lambda stage, pct: events.append((stage, pct)),
        )

        assert run_once(engine, deps=deps) is True

        seen_stages = [s for s, _ in events]
        for stage in PIPELINE_STAGES:
            assert stage in seen_stages
            assert (stage, 0) in events
            assert (stage, 100) in events

        # Ensure stages ran in exact order.
        first_indices = [seen_stages.index(s) for s in PIPELINE_STAGES]
        assert first_indices == sorted(first_indices)

        with DBSession(engine) as db:
            done_job = db.get(Job, job_id)
            done_video = db.get(Video, video_id)
            clips = list(db.exec(select(Clip).where(Clip.video_id == video_id)).all())

        assert done_job is not None and done_job.status == "done" and done_job.progress == 100
        assert done_video is not None and done_video.status == "ready" and done_video.duration == 40.0
        assert len(clips) == 1
        assert clips[0].file_path is not None and clips[0].file_path.endswith("/clip.mp4")
        assert clips[0].srt_path is not None and clips[0].srt_path.endswith("/captions.srt")
        assert clips[0].thumb_path is not None and clips[0].thumb_path.endswith("/thumbnail.jpg")
        assert not (videos_dir / video_id / "clips" / clips[0].id / "raw.mp4").exists()
    finally:
        engine.dispose()


def test_retry_cleans_stale_temp_files_and_skips_finished_stages(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    videos_dir = tmp_path / "videos"
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="retry_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="Retry Test",
                duration=40.0,
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            clip = Clip(
                video_id=video.id,
                start=0.0,
                end=35.0,
                headline="Already picked",
                reason="Cached.",
                hook=80,
                engagement=80,
                score=80.0,
            )
            db.add(clip)
            db.flush()
            job = Job(video_id=video.id, type="process_video", status="queued")
            db.add(job)
            db.commit()
            video_id = video.id
            clip_id = clip.id
            job_id = job.id

        vdir = videos_dir / video_id
        clip_dir = vdir / "clips" / clip_id
        clip_dir.mkdir(parents=True)
        (vdir / "work.mp4").write_bytes(b"work")
        (vdir / "preview.mp4").write_bytes(b"prev")
        (vdir / "transcript.json").write_text(
            '{"words": [{"i": 0, "start": 0.1, "end": 0.4, "text": "Hi", "probability": 0.9}]}',
            encoding="utf-8",
        )
        # Leftover partial temp file from an earlier crash must be removed.
        stale_tmp = clip_dir / "clip.tmp.mp4"
        stale_tmp.write_bytes(b"partial")

        called: list[str] = []

        def _fail(name: str):
            def _inner(*_args, **_kwargs):
                called.append(name)
                raise AssertionError(f"{name} should have been skipped on retry")
            return _inner

        def _fake_render(_w, _s, _e, out: Path, **_kw) -> Path:
            called.append("render")
            out.write_bytes(b"raw")
            return out

        def _fake_frames(_raw: Path, fdir: Path, keep: int = 3):
            called.append("frames")
            fdir.mkdir(parents=True, exist_ok=True)
            cands = []
            for idx in range(1, keep + 1):
                p = fdir / f"frame_{idx}.jpg"
                p.write_bytes(b"jpg")
                cands.append(SimpleNamespace(path=p))
            return cands

        def _fake_thumb(_f: Path, out: Path, **_kw) -> Path:
            called.append("thumb")
            out.write_bytes(b"thumb")
            return out

        deps = WorkerDeps(
            videos_dir=videos_dir,
            download_youtube=_fail("download_youtube"),
            make_working_copy=_fail("make_working_copy"),
            make_preview_copy=_fail("make_preview_copy"),
            transcribe_video=_fail("transcribe_video"),
            select_clips=_fail("select_clips"),
            render_tracked_vertical=_fake_render,
            write_ass_captions=lambda _w, _s, _e, out, **_kw: out.write_text("ass", encoding="utf-8") and out,
            burn_in_captions=lambda _i, _a, out: out.write_bytes(b"mp4") and out,
            normalize_loudness=lambda _src, out: out.write_bytes(b"norm") and out,
            write_srt_captions=lambda _w, _s, _e, out: out.write_text("srt", encoding="utf-8") and out,
            select_best_frames=_fake_frames,
            render_thumbnail=_fake_thumb,
        )

        assert run_once(engine, deps=deps) is True
        assert called == ["render", "frames", "thumb"]
        assert not stale_tmp.exists()

        with DBSession(engine) as db:
            done_job = db.get(Job, job_id)
            assert done_job is not None and done_job.status == "done" and done_job.progress == 100
    finally:
        engine.dispose()


def test_recover_interrupted_jobs_requeues_under_3_and_fails_at_3(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="rec_user", password_hash="hashed")
            db.add(user)
            db.flush()
            v1 = Video(user_id=user.id, source_type="upload", title="V1", status="working", rights_confirmed=True)
            v2 = Video(user_id=user.id, source_type="upload", title="V2", status="working", rights_confirmed=True)
            v3 = Video(user_id=user.id, source_type="upload", title="V3", status="working", rights_confirmed=True)
            db.add_all([v1, v2, v3])
            db.flush()
            j1 = Job(video_id=v1.id, type="process_video", status="running", attempts=1)
            j2 = Job(video_id=v2.id, type="process_video", status="running", attempts=2)
            j3 = Job(video_id=v3.id, type="process_video", status="running", attempts=3)
            db.add_all([j1, j2, j3])
            db.commit()
            ids = (v1.id, v2.id, v3.id, j1.id, j2.id, j3.id)

        result = recover_interrupted_jobs(engine)
        assert result.requeued == 2
        assert result.failed == 1

        with DBSession(engine) as db:
            v1_r, v2_r, v3_r = db.get(Video, ids[0]), db.get(Video, ids[1]), db.get(Video, ids[2])
            j1_r, j2_r, j3_r = db.get(Job, ids[3]), db.get(Job, ids[4]), db.get(Job, ids[5])
            assert j1_r is not None and j1_r.status == "queued" and j1_r.attempts == 1
            assert j2_r is not None and j2_r.status == "queued" and j2_r.attempts == 2
            assert j3_r is not None and j3_r.status == "failed" and j3_r.error == INTERRUPTED_JOB_ERROR
            assert v1_r is not None and v1_r.status == "waiting"
            assert v2_r is not None and v2_r.status == "waiting"
            assert v3_r is not None and v3_r.status == "failed"

        # Running recovery again does nothing once jobs are no longer `running`.
        second = recover_interrupted_jobs(engine)
        assert second.requeued == 0 and second.failed == 0
    finally:
        engine.dispose()


def test_cancelled_job_stops_without_becoming_failed(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="cancel_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="Cancel me",
                status="working",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            job = Job(video_id=video.id, type="process_video", status="queued")
            db.add(job)
            db.commit()
            video_id = video.id
            job_id = job.id

        from app.worker import _StageReporter

        def _cancelling_handler(eng, active_job):
            with DBSession(eng) as db:
                j = db.get(Job, active_job.id)
                v = db.get(Video, active_job.video_id)
                assert j is not None and v is not None
                j.status = "cancelled"
                v.status = "failed"
                db.add(j)
                db.add(v)
                db.commit()
            reporter = _StageReporter(eng, active_job.id, active_job.video_id, None)
            reporter.report("transcribe", 40)
            raise AssertionError("Should have raised JobCancelled")

        assert run_once(engine, handler=_cancelling_handler) is True

        with DBSession(engine) as db:
            final_job = db.get(Job, job_id)
            final_video = db.get(Video, video_id)
        assert final_job is not None and final_job.status == "cancelled"
        assert final_video is not None and final_video.status == "failed"
    finally:
        engine.dispose()


def test_youtube_download_moves_media_file_not_folder(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    videos_dir = tmp_path / "videos"
    engine = create_db_engine(db_path)
    try:
        init_db(engine)
        with DBSession(engine) as db:
            user = User(username="yt_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="youtube",
                source_url="https://www.youtube.com/watch?v=25qkuX8qzQo",
                title="orig",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            job = Job(video_id=video.id, type="process_video", status="queued")
            db.add(job)
            db.commit()
            video_id = video.id
            job_id = job.id

        received_source: list[tuple[Path, bool, bytes]] = []

        def _fake_download(_url: str, *, base_dir: Path, on_progress=None):
            dl_dir = base_dir / "dl123"
            dl_dir.mkdir(parents=True)
            src_file = dl_dir / "source.mp4"
            src_file.write_bytes(b"real-video-bytes")
            if on_progress is not None:
                on_progress(100.0)
            yt_info = SimpleNamespace(title="Downloaded Title", duration=40.0)
            media_info = SimpleNamespace(source_path=src_file, duration=40.0)
            return "dl123", dl_dir, yt_info, media_info

        def _fake_work(source_path: Path, video_dir: Path):
            received_source.append(
                (source_path, source_path.is_file(), source_path.read_bytes())
            )
            out = video_dir / "work.mp4"
            out.write_bytes(b"work")
            return SimpleNamespace(source_path=out, duration=40.0)

        def _fake_preview(_work: Path, video_dir: Path):
            out = video_dir / "preview.mp4"
            out.write_bytes(b"preview")
            return SimpleNamespace(source_path=out, duration=40.0)

        words = [
            Word(i=i, start=i * 0.5, end=i * 0.5 + 0.4, text=f"w{i}", probability=0.95)
            for i in range(60)
        ]

        def _fake_transcribe(video_dir: Path, **_kw):
            t_path = video_dir / "transcript.json"
            t_path.write_text('{"words": []}', encoding="utf-8")
            return TranscriptResult(
                transcript_path=t_path,
                words=words,
                sentences=[Sentence(id=0, start=0.0, end=30.0, text="Sample.", start_word_i=0, end_word_i=59)],
                duration=40.0,
                elapsed_seconds=0.1,
            )

        def _fake_select(_words, _sentences, _provider, **_kw):
            return [
                ClipCandidate(
                    start=0.0,
                    end=35.0,
                    start_sentence=0,
                    end_sentence=0,
                    headline="Hook",
                    reason="Strong.",
                    description="Desc.",
                    hashtags=["#one"],
                    hook=80,
                    engagement=80,
                    wpm_score=90.0,
                    pause_score=90.0,
                    pacing=90.0,
                    score=83.5,
                )
            ]

        def _write_bytes(_w, _s, _e, out: Path, **_kw) -> Path:
            out.write_bytes(b"raw")
            return out

        def _fake_frames(_raw: Path, fdir: Path, keep: int = 3):
            fdir.mkdir(parents=True, exist_ok=True)
            cands = []
            for idx in range(1, keep + 1):
                p = fdir / f"frame_{idx}.jpg"
                p.write_bytes(b"jpg")
                cands.append(SimpleNamespace(path=p))
            return cands

        def _fake_thumb(_f: Path, out: Path, **_kw) -> Path:
            out.write_bytes(b"thumb")
            return out

        deps = WorkerDeps(
            videos_dir=videos_dir,
            download_youtube=_fake_download,
            make_working_copy=_fake_work,
            make_preview_copy=_fake_preview,
            transcribe_video=_fake_transcribe,
            get_clip_provider=lambda: FakeClipProvider(),
            select_clips=_fake_select,
            render_tracked_vertical=_write_bytes,
            write_ass_captions=lambda _w, _s, _e, out, **_kw: out.write_text("ass", encoding="utf-8") and out,
            burn_in_captions=lambda _i, _a, out: out.write_bytes(b"mp4") and out,
            normalize_loudness=lambda _src, out: out.write_bytes(b"norm") and out,
            write_srt_captions=lambda _w, _s, _e, out: out.write_text("srt", encoding="utf-8") and out,
            select_best_frames=_fake_frames,
            render_thumbnail=_fake_thumb,
        )

        assert run_once(engine, deps=deps) is True
        expected_source = videos_dir / video_id / "source.mp4"
        assert received_source == [(expected_source, True, b"real-video-bytes")]
        assert expected_source.is_file()
        assert not (videos_dir / video_id / "_dl").exists()

        with DBSession(engine) as db:
            done_job = db.get(Job, job_id)
            done_video = db.get(Video, video_id)
        assert done_job is not None and done_job.status == "done"
        assert done_video is not None and done_video.title == "Downloaded Title"
    finally:
        engine.dispose()
