from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Video
from app.pipeline.captions import ASS_LIME, ASS_YELLOW, build_ass_content
from app.pipeline.render import denoise_audio, render_aspect_export
from app.pipeline.transcribe import Word


def _make_sample_video(path: Path) -> None:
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
            "color=c=0x1e2a4a:s=640x360:r=30:d=1.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.2",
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


def _probe_dims(path: Path) -> tuple[int, int]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0:s=x",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
        shell=False,
    )
    w, h = proc.stdout.strip().split("x")
    return int(w), int(h)


def test_captions_default_1080x1920_and_secondary_important_word_colour() -> None:
    words = [
        Word(i=0, start=0.0, end=0.4, text="Start", probability=0.95),
        Word(i=1, start=0.4, end=0.8, text="today", probability=0.95),
    ]
    default_ass = build_ass_content(
        words,
        0.0,
        2.0,
        highlight_word_indices={1},
    )
    assert "PlayResX: 1080" in default_ass
    assert "PlayResY: 1920" in default_ass
    # Word 0 active line keeps spoken highlight on Start and lime on important word `today`.
    assert f"{{\\c{ASS_YELLOW}}}Start{{\\r}}" in default_ass
    assert f"{{\\c{ASS_LIME}}}today{{\\r}}" in default_ass

    square_ass = build_ass_content(words, 0.0, 2.0, play_res_x=1080, play_res_y=1080)
    assert "PlayResX: 1080" in square_ass and "PlayResY: 1080" in square_ass


def test_denoise_and_aspect_exports_real_ffmpeg(tmp_path: Path) -> None:
    src = tmp_path / "work.mp4"
    _make_sample_video(src)

    denoised = tmp_path / "denoised.mp4"
    denoise_audio(src, denoised)
    assert denoised.exists() and denoised.stat().st_size > 0

    square = tmp_path / "square.mp4"
    render_aspect_export(src, 0.0, 1.0, square, "1:1")
    assert _probe_dims(square) == (1080, 1080)

    wide = tmp_path / "wide.mp4"
    render_aspect_export(src, 0.0, 1.0, wide, "16:9")
    assert _probe_dims(wide) == (1920, 1080)


def test_waveform_endpoint_caches_and_checks_ownership(tmp_path: Path) -> None:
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
            title="Wave",
            duration=1.2,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.commit()
        vid = video.id

    vdir = videos_dir / vid
    vdir.mkdir(parents=True)
    _make_sample_video(vdir / "work.mp4")

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = TestClient(app)
        bob = TestClient(app)
        alice.post("/api/login", json={"username": "alice", "password": "alice-pass-1"}, headers=csrf)
        bob.post("/api/login", json={"username": "bob", "password": "bob-pass-2"}, headers=csrf)

        resp = alice.get(f"/api/videos/{vid}/waveform?bars=60")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["peaks"]) == 60
        assert (vdir / "waveform.json").is_file()

        assert bob.get(f"/api/videos/{vid}/waveform").status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
