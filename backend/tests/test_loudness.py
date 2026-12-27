from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video
from app.pipeline.render import normalize_loudness


def _make_quiet_video(path: Path) -> None:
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
            "color=c=0x112233:s=320x568:r=30:d=1.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-af",
            "volume=0.05",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            str(path),
        ],
        check=True,
        shell=False,
    )


def _mean_volume_db(path: Path) -> float:
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        shell=False,
    )
    for line in proc.stderr.splitlines():
        if "mean_volume:" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0].strip())
    raise AssertionError(f"mean_volume not found in ffmpeg stderr:\n{proc.stderr}")


def test_normalize_loudness_raises_quiet_audio_and_keeps_48khz(tmp_path: Path) -> None:
    src = tmp_path / "quiet.mp4"
    out = tmp_path / "loud.mp4"
    _make_quiet_video(src)
    before_db = _mean_volume_db(src)

    normalize_loudness(src, out)
    assert out.exists() and out.stat().st_size > 0
    after_db = _mean_volume_db(out)
    assert after_db > before_db + 5.0

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
        shell=False,
    )
    assert probe.stdout.strip() == "48000"


def test_even_loudness_defaults_on_and_can_be_toggled(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    user = create_user(engine, "alice", "alice-pass-1")
    login_rate_limiter.reset()
    with DBSession(engine) as db:
        video = Video(
            user_id=user.id,
            source_type="upload",
            title="Loudness Test",
            duration=40.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip = Clip(video_id=video.id, start=0.0, end=30.0, headline="Clip")
        db.add(clip)
        db.commit()
        vid, cid = video.id, clip.id

    app.dependency_overrides[get_engine] = lambda: engine
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        client = TestClient(app)
        assert (
            client.post(
                "/api/login",
                json={"username": "alice", "password": "alice-pass-1"},
                headers=csrf,
            ).status_code
            == 200
        )
        listing = client.get(f"/api/videos/{vid}/clips").json()["clips"]
        assert listing[0]["even_loudness"] is True

        patched = client.patch(
            f"/api/clips/{cid}",
            json={"even_loudness": False},
            headers=csrf,
        )
        assert patched.status_code == 200
        assert patched.json()["clip"]["even_loudness"] is False
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
