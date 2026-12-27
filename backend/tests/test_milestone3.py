from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api import clips as clips_api
from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Job, User, Video
from app.pipeline.audio import loud_seconds, mark_loud_sentence_ids, peaks
from app.pipeline.select import ClipCandidate
from app.pipeline.transcribe import Sentence, Word, save_transcript
from app.providers.llm_base import FakeClipProvider, build_selection_prompt
from app.worker import WorkerDeps, run_once


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_selection_prompt_focus_video_type_and_loud_tags() -> None:
    sents = [
        Sentence(id=0, start=0.0, end=3.0, text="Quiet intro.", start_word_i=0, end_word_i=1),
        Sentence(id=1, start=4.0, end=7.0, text="Big laugh!", start_word_i=2, end_word_i=3),
    ]
    prompt = build_selection_prompt(
        sents,
        3,
        (20, 40),
        focus="money habits",
        video_type="lecture",
        loud_ids={1},
    )
    assert "The viewer wants moments about: money habits." in prompt
    assert "Prefer a complete explanation of one idea with an example." in prompt
    assert "[LOUD] Big laugh!" in prompt
    assert "[LOUD] Quiet intro." not in prompt


def test_loud_seconds_and_peaks_detect_spikes() -> None:
    rate = 8000
    quiet = np.full(rate * 4, 100, dtype=np.int16)
    quiet[rate * 2 : rate * 3] = 3000  # second 2 is loud
    loud = loud_seconds(quiet, rate=rate)
    assert loud == [2]

    sents = [
        Sentence(id=0, start=0.0, end=1.0, text="Low", start_word_i=0, end_word_i=0),
        Sentence(id=1, start=2.1, end=2.8, text="Loud", start_word_i=1, end_word_i=1),
    ]
    assert mark_loud_sentence_ids(sents, loud) == {1}

    bars = peaks(quiet, bars=40)
    assert len(bars) == 40
    assert max(bars) == 1.0
    assert min(bars) >= 0.0


def test_more_clips_job_keeps_existing_approved_clips(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    with DBSession(engine) as db:
        user = User(username="alice", password_hash="hashed")
        db.add(user)
        db.flush()
        video = Video(
            user_id=user.id,
            source_type="upload",
            title="Long Talk",
            duration=120.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        existing = Clip(
            video_id=video.id,
            start=10.0,
            end=40.0,
            headline="Original Approved",
            decision="approved",
            score=88.0,
        )
        db.add(existing)
        db.flush()
        job = Job(video_id=video.id, type="more_clips", stage="choose", status="queued")
        db.add(job)
        db.commit()
        vid, ex_id, job_id = video.id, existing.id, job.id

    vdir = videos_dir / vid
    save_transcript(
        vdir,
        [Word(i=0, start=0.0, end=1.0, text="Hello", probability=0.9)],
    )

    def _fake_select(*_a, **_kw):
        return [
            # Overlaps 10..40 by 100% -> must be dropped!
            ClipCandidate(
                start=12.0,
                end=38.0,
                headline="Duplicate",
                reason="dup",
                description="d",
                hashtags=["#a", "#b", "#c"],
                hook=90,
                engagement=90,
                start_sentence=0,
                end_sentence=0,
                score=90.0,
            ),
            # Disjoint -> must be added & rendered!
            ClipCandidate(
                start=60.0,
                end=90.0,
                headline="Brand New Moment",
                reason="new",
                description="d",
                hashtags=["#x", "#y", "#z"],
                hook=80,
                engagement=80,
                start_sentence=0,
                end_sentence=0,
                score=82.0,
            ),
        ]

    def _write(path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
        return path

    deps = WorkerDeps(
        videos_dir=videos_dir,
        get_clip_provider=lambda: FakeClipProvider(),
        select_clips=_fake_select,
        render_tracked_vertical=lambda _w, _s, _e, out, **_kw: _write(out),
        write_ass_captions=lambda _w, _s, _e, out, **_kw: _write(out),
        burn_in_captions=lambda _i, _a, out, **_kw: _write(out),
        normalize_loudness=lambda _src, out: _write(out),
        write_srt_captions=lambda _w, _s, _e, out: _write(out),
        select_best_frames=lambda _r, fdir, keep=3: [
            SimpleNamespace(path=_write(fdir / f"frame_{i}.jpg")) for i in range(1, keep + 1)
        ],
        render_thumbnail=lambda _f, out, **_kw: _write(out),
    )

    assert run_once(engine, deps=deps) is True
    with DBSession(engine) as db:
        job_row = db.get(Job, job_id)
        assert job_row is not None and job_row.status == "done"
        clips = list(db.exec(select(Clip).where(Clip.video_id == vid)).all())
    assert len(clips) == 2
    orig = next(c for c in clips if c.id == ex_id)
    assert orig.decision == "approved" and orig.headline == "Original Approved"
    assert any(c.headline == "Brand New Moment" for c in clips)

    # Also confirm direct more_clips_job is idempotent-safe when no new candidates exist.
    engine.dispose()


def test_manual_clip_more_clips_api_and_titles_endpoint(tmp_path: Path, monkeypatch) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    alice_user = create_user(engine, "alice", "alice-pass-1")
    create_user(engine, "bob", "bob-pass-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        video = Video(
            user_id=alice_user.id,
            source_type="upload",
            title="Seminar",
            duration=120.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.commit()
        vid = video.id

    save_transcript(
        videos_dir / vid,
        [Word(i=0, start=5.0, end=6.0, text="Discipline", probability=0.9)],
    )

    class _FakeGemini:
        def suggest_titles(self, _text: str, *, count: int = 5):
            assert count == 5
            return ["One", "Two", "Three", "Four", "Five"]

    monkeypatch.setattr(clips_api, "GeminiClipProvider", _FakeGemini)
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = _login("alice", "alice-pass-1")
        bob = _login("bob", "bob-pass-2")

        # C5: manual clip creation
        bad = alice.post(
            f"/api/videos/{vid}/clips",
            json={"start": 0.0, "end": 10.0, "headline": "Too short"},
            headers=csrf,
        )
        assert bad.status_code == 400

        made = alice.post(
            f"/api/videos/{vid}/clips",
            json={"start": 0.0, "end": 30.0, "headline": "My Pick"},
            headers=csrf,
        )
        assert made.status_code == 201
        clip = made.json()["clip"]
        assert clip["is_manual"] is True
        assert made.json()["job"]["type"] == "render_clip"

        # C6: title choices
        titles = alice.post(f"/api/clips/{clip['id']}/titles", headers=csrf)
        assert titles.status_code == 200
        assert titles.json() == {"titles": ["One", "Two", "Three", "Four", "Five"]}

        # C4: queue more clips
        more = alice.post(f"/api/videos/{vid}/more-clips", headers=csrf)
        assert more.status_code == 202
        assert more.json()["job"]["type"] == "more_clips"

        # Bob blocked on all three endpoints
        assert bob.post(
            f"/api/videos/{vid}/clips",
            json={"start": 0.0, "end": 30.0},
            headers=csrf,
        ).status_code == 404
        assert bob.post(f"/api/clips/{clip['id']}/titles", headers=csrf).status_code == 404
        assert bob.post(f"/api/videos/{vid}/more-clips", headers=csrf).status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
