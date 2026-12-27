from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Job, User, Video
from app.pipeline.captions import CAPTION_STYLES, build_ass_content
from app.pipeline.render import apply_raw_effects, burn_in_captions
from app.pipeline.tighten import keep_intervals, new_time
from app.pipeline.transcribe import Sentence, TranscriptResult, Word
from app.providers.gemini import GeminiClipProvider
from app.providers.llm_base import FakeClipProvider, LLMProviderError
from app.worker import WorkerDeps, run_once


def _make_sample_mp4(path: Path, duration: float = 2.0) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x568:rate=30:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={duration}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
        shell=False,
    )
    return path


def test_tighten_keep_intervals_and_new_time() -> None:
    words = [
        Word(i=0, start=0.2, end=0.5, text="Hello", probability=0.9),
        Word(i=1, start=0.5, end=0.8, text="um", probability=0.9),
        Word(i=2, start=0.8, end=1.1, text="world.", probability=0.9),
        Word(i=3, start=2.5, end=2.9, text="Next.", probability=0.9),
    ]
    ranges = keep_intervals(words, drop_fillers=True)
    assert len(ranges) == 3
    assert new_time(2.5, ranges) < 2.5
    assert new_time(0.2, ranges) == pytest.approx(0.12, abs=0.01)


def test_new_caption_styles_render_ass() -> None:
    words = [Word(i=0, start=0.1, end=0.5, text="Namaste", probability=0.95)]
    for style in ("neon_lime", "minimal"):
        assert style in CAPTION_STYLES
        ass = build_ass_content(words, 0.0, 1.0, style=style, headline="Test")
        assert "Dialogue:" in ass


def test_apply_raw_effects_and_progress_bar_real_ffmpeg(tmp_path: Path) -> None:
    raw = _make_sample_mp4(tmp_path / "raw.mp4", duration=2.0)
    fx = tmp_path / "fx.mp4"
    apply_raw_effects(
        raw,
        fx,
        color_look="warm",
        punch_in=True,
        tighten_ranges=[(0.0, 0.6), (0.9, 1.5)],
    )
    assert fx.exists() and fx.stat().st_size > 0

    ass = tmp_path / "captions.ass"
    ass.write_text(
        build_ass_content(
            [Word(i=0, start=0.1, end=0.5, text="Hi", probability=0.9)],
            0.0,
            1.2,
            style="neon_lime",
        ),
        encoding="utf-8",
    )
    out = tmp_path / "final.mp4"
    burn_in_captions(fx, ass, out, progress_bar=True, clip_duration=1.2)
    assert out.exists() and out.stat().st_size > 0


def test_short_mode_uses_low_word_limit_and_creates_one_clip(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    try:
        with DBSession(engine) as db:
            user = User(username="short_user", password_hash="hashed")
            db.add(user)
            db.flush()
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="My Short",
                duration=30.0,
                mode="short",
                style="neon_lime",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            job = Job(video_id=video.id, type="process_video", status="queued")
            db.add(job)
            db.commit()
            vid_id, job_id = video.id, job.id

        vdir = videos_dir / vid_id
        vdir.mkdir(parents=True)
        (vdir / "work.mp4").write_bytes(b"work")
        (vdir / "preview.mp4").write_bytes(b"preview")

        seen_min_words: list[int] = []
        words = [
            Word(i=i, start=i * 0.6, end=i * 0.6 + 0.4, text=f"w{i}", probability=0.95)
            for i in range(6)
        ]

        def _fake_transcribe(video_dir: Path, **kw):
            seen_min_words.append(kw.get("min_words", 50))
            t = video_dir / "transcript.json"
            t.write_text('{"words": []}', encoding="utf-8")
            return TranscriptResult(
                transcript_path=t,
                words=words,
                sentences=[
                    Sentence(id=0, start=0.0, end=4.0, text="Short test.", start_word_i=0, end_word_i=5)
                ],
                duration=30.0,
                elapsed_seconds=0.1,
            )

        def _fake_frames(_raw: Path, fdir: Path, keep: int = 3):
            fdir.mkdir(parents=True, exist_ok=True)
            cands = []
            for idx in range(1, keep + 1):
                p = fdir / f"frame_{idx}.jpg"
                p.write_bytes(b"jpg")
                cands.append(SimpleNamespace(path=p))
            return cands

        deps = WorkerDeps(
            videos_dir=videos_dir,
            transcribe_video=_fake_transcribe,
            get_clip_provider=lambda: FakeClipProvider(),
            render_tracked_vertical=lambda _w, _s, _e, out, **_kw: out.write_bytes(b"raw") and out,
            write_ass_captions=lambda _w, _s, _e, out, **_kw: out.write_text("ass", encoding="utf-8") and out,
            burn_in_captions=lambda _i, _a, out, **_kw: out.write_bytes(b"mp4") and out,
            normalize_loudness=lambda _src, out: out.write_bytes(b"norm") and out,
            write_srt_captions=lambda _w, _s, _e, out: out.write_text("srt", encoding="utf-8") and out,
            select_best_frames=_fake_frames,
            render_thumbnail=lambda _f, out, **_kw: out.write_bytes(b"thumb") and out,
        )

        assert run_once(engine, deps=deps) is True
        assert seen_min_words == [5]

        with DBSession(engine) as db:
            done_job = db.get(Job, job_id)
            clips = list(db.exec(select(Clip).where(Clip.video_id == vid_id)).all())
        assert done_job is not None and done_job.status == "done"
        assert len(clips) == 1
        assert clips[0].start == 0.0 and clips[0].end == 30.0
    finally:
        engine.dispose()


def test_part_e_clip_options_short_trim_and_romanize(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    alice_user = create_user(engine, "alice", "password-1")
    create_user(engine, "bob", "password-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        video = Video(
            user_id=alice_user.id,
            source_type="upload",
            title="Short Hindi",
            duration=30.0,
            mode="short",
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip = Clip(
            video_id=video.id,
            start=0.0,
            end=20.0,
            headline="नौकरी",
            score=80.0,
        )
        db.add(clip)
        db.commit()
        vid_id, clip_id = video.id, clip.id

    vdir = videos_dir / vid_id
    vdir.mkdir(parents=True)
    (vdir / "transcript.json").write_text(
        json.dumps(
            {
                "words": [
                    {"i": 0, "start": 0.2, "end": 0.6, "text": "नौकरी", "probability": 0.9},
                    {"i": 1, "start": 0.7, "end": 1.1, "text": "है", "probability": 0.9},
                ]
            }
        ),
        encoding="utf-8",
    )

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        alice = TestClient(app)
        bob = TestClient(app)
        assert (
            alice.post("/api/login", json={"username": "alice", "password": "password-1"}, headers=csrf).status_code
            == 200
        )
        assert (
            bob.post("/api/login", json={"username": "bob", "password": "password-2"}, headers=csrf).status_code
            == 200
        )

        # Short mode permits trimming down to 3s and saves Part E options.
        patched = alice.patch(
            f"/api/clips/{clip_id}",
            json={
                "start": 0.0,
                "end": 10.0,
                "style": "minimal",
                "color_look": "mono",
                "progress_bar": True,
                "punch_in": True,
                "tighten": True,
            },
            headers=csrf,
        )
        assert patched.status_code == 200
        c = patched.json()["clip"]
        assert c["style"] == "minimal"
        assert c["color_look"] == "mono"
        assert c["progress_bar"] is True
        assert c["punch_in"] is True
        assert c["tighten"] is True

        # Cross-user romanize returns 404.
        assert bob.post(f"/api/clips/{clip_id}/romanize", headers=csrf).status_code == 404

        # Count mismatch leaves caption_edits unchanged.
        def _bad_romanize(self, _words):
            raise LLMProviderError("romanize_count_mismatch", "Word count did not match.")

        monkeypatch.setattr(GeminiClipProvider, "romanize_words", _bad_romanize)
        bad = alice.post(f"/api/clips/{clip_id}/romanize", headers=csrf)
        assert bad.status_code == 400
        assert alice.get(f"/api/videos/{vid_id}/clips").json()["clips"][0]["caption_edits"] == {}

        # Matching count writes Hinglish words into caption_edits.
        monkeypatch.setattr(
            GeminiClipProvider,
            "romanize_words",
            lambda _self, _words: ["Naukri", "hai"],
        )
        ok = alice.post(f"/api/clips/{clip_id}/romanize", headers=csrf)
        assert ok.status_code == 200
        assert ok.json()["clip"]["caption_edits"] == {"0": "Naukri", "1": "hai"}
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
