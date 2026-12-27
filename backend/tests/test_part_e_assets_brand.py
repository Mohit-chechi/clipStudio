from __future__ import annotations

import io
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session as DBSession

from app.api.brand import get_brand_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video
from app.pipeline.captions import hex_to_ass_color
from app.pipeline.render import (
    apply_brand_logo,
    list_audio_assets,
    mix_audio_effects,
    resolve_audio_asset,
)


def _make_mp4(path: Path, duration: float = 1.5) -> Path:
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
            f"testsrc=size=1080x1920:rate=30:duration={duration}",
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


def _make_wav(path: Path, duration: float = 0.5, freq: int = 880) -> Path:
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
            f"sine=frequency={freq}:duration={duration}",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(path),
        ],
        check=True,
        shell=False,
    )
    return path


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (64, 64), (117, 102, 232, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_hex_to_ass_color_conversion() -> None:
    assert hex_to_ass_color("#FFD60A") == "&H000AD6FF&"
    assert hex_to_ass_color("invalid") is None
    assert hex_to_ass_color("") is None


def test_audio_asset_safety_and_real_ffmpeg_mix_and_logo(tmp_path: Path) -> None:
    sfx_dir = tmp_path / "sfx"
    music_dir = tmp_path / "music"
    sfx_dir.mkdir()
    music_dir.mkdir()
    sfx = _make_wav(sfx_dir / "whoosh.wav", duration=0.4, freq=900)
    music = _make_wav(music_dir / "bed.wav", duration=1.5, freq=220)
    (sfx_dir / "notes.txt").write_text("ignore", encoding="utf-8")

    assert list_audio_assets(sfx_dir) == ["whoosh.wav"]
    assert resolve_audio_asset(sfx_dir, "whoosh.wav") == sfx.resolve()
    assert resolve_audio_asset(sfx_dir, "none") is None
    assert resolve_audio_asset(sfx_dir, "../music/bed.wav") is None

    video = _make_mp4(tmp_path / "clip.mp4", duration=1.5)
    logo = tmp_path / "logo.png"
    logo.write_bytes(_png_bytes())

    branded = tmp_path / "branded.mp4"
    apply_brand_logo(video, logo, branded)
    assert branded.exists() and branded.stat().st_size > 0

    mixed = tmp_path / "mixed.mp4"
    mix_audio_effects(branded, mixed, sfx_path=sfx, music_path=music)
    assert mixed.exists() and mixed.stat().st_size > 0


def test_brand_kit_endpoints_and_audio_patch_isolation(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    brand_dir = tmp_path / "brand"
    init_db(engine)
    alice_user = create_user(engine, "alice", "password-1")
    create_user(engine, "bob", "password-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        v = Video(user_id=alice_user.id, source_type="upload", title="V", status="ready", rights_confirmed=True)
        db.add(v)
        db.flush()
        c = Clip(video_id=v.id, start=0.0, end=30.0, headline="H", score=80.0)
        db.add(c)
        db.commit()
        clip_id = c.id

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_brand_dir] = lambda: brand_dir
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        alice = TestClient(app)
        bob = TestClient(app)
        assert alice.post("/api/login", json={"username": "alice", "password": "password-1"}, headers=csrf).status_code == 200
        assert bob.post("/api/login", json={"username": "bob", "password": "password-2"}, headers=csrf).status_code == 200

        # Invalid colour rejected; valid colour saved.
        assert alice.patch("/api/brand", json={"brand_color": "red"}, headers=csrf).status_code == 400
        ok_color = alice.patch("/api/brand", json={"brand_color": "#b8d96a"}, headers=csrf)
        assert ok_color.status_code == 200
        assert ok_color.json()["brand_color"] == "#B8D96A"

        # Non-PNG logo rejected; valid PNG saved and isolated from Bob.
        assert (
            alice.post("/api/brand/logo", content=b"not-a-png", headers={**csrf, "Content-Type": "image/png"}).status_code
            == 400
        )
        up = alice.post(
            "/api/brand/logo",
            content=_png_bytes(),
            headers={**csrf, "Content-Type": "image/png"},
        )
        assert up.status_code == 200
        assert up.json()["has_logo"] is True
        assert alice.get("/api/brand/logo").status_code == 200
        assert bob.get("/api/brand/logo").status_code == 404

        # Audio asset listing + safe clip patch validation.
        assert "sfx" in alice.get("/api/assets/audio").json()
        assert alice.patch(f"/api/clips/{clip_id}", json={"sfx": "../bad.wav"}, headers=csrf).status_code == 400
        patched = alice.patch(f"/api/clips/{clip_id}", json={"sfx": "whoosh.wav", "music": "bed.mp3"}, headers=csrf)
        assert patched.status_code == 200
        assert patched.json()["clip"]["sfx"] == "whoosh.wav"
        assert patched.json()["clip"]["music"] == "bed.mp3"

        # Delete removes Alice's logo cleanly.
        assert alice.delete("/api/brand/logo", headers=csrf).status_code == 200
        assert alice.get("/api/brand").json()["has_logo"] is False
        assert alice.get("/api/brand/logo").status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
