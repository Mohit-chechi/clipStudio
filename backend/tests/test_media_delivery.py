from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    r = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert r.status_code == 200
    return client


def test_media_delivery_supports_range_seeking_download_names_and_ownership(tmp_path: Path) -> None:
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
            title="Range Test",
            duration=35.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip = Clip(
            video_id=video.id,
            start=0.0,
            end=30.0,
            headline="Wild/Hook: 100%!",
            file_path=f"{video.id}/clips/c1/clip.mp4",
            srt_path=f"{video.id}/clips/c1/captions.srt",
            thumb_path=f"{video.id}/clips/c1/thumbnail.jpg",
        )
        db.add(clip)
        db.commit()
        vid_id, clip_id = video.id, clip.id

    payload = bytes(range(256))  # exact 256 deterministic bytes
    vdir = videos_dir / vid_id
    cdir = vdir / "clips" / "c1"
    cdir.mkdir(parents=True)
    (vdir / "preview.mp4").write_bytes(payload)
    (cdir / "clip.mp4").write_bytes(payload)
    (cdir / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
    (cdir / "thumbnail.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        alice = _login("alice", "password-1")
        bob = _login("bob", "password-2")

        # Bob gets 404 on every media delivery route.
        for path in (
            f"/api/videos/{vid_id}/preview",
            f"/api/clips/{clip_id}/file",
            f"/api/clips/{clip_id}/srt",
            f"/api/clips/{clip_id}/thumbnail",
        ):
            assert bob.get(path).status_code == 404

        # Full GET returns 200 + Accept-Ranges: bytes.
        full = alice.get(f"/api/videos/{vid_id}/preview")
        assert full.status_code == 200
        assert full.headers["accept-ranges"] == "bytes"
        assert full.content == payload

        # Bounded byte range -> 206 Partial Content.
        r1 = alice.get(f"/api/clips/{clip_id}/file", headers={"Range": "bytes=10-25"})
        assert r1.status_code == 206
        assert r1.headers["content-range"] == "bytes 10-25/256"
        assert r1.headers["content-length"] == "16"
        assert r1.content == payload[10:26]

        # Open-ended byte range -> 206.
        r2 = alice.get(f"/api/clips/{clip_id}/file", headers={"Range": "bytes=250-"})
        assert r2.status_code == 206
        assert r2.headers["content-range"] == "bytes 250-255/256"
        assert r2.content == payload[250:]

        # Suffix byte range -> 206.
        r3 = alice.get(f"/api/clips/{clip_id}/file", headers={"Range": "bytes=-4"})
        assert r3.status_code == 206
        assert r3.headers["content-range"] == "bytes 252-255/256"
        assert r3.content == payload[-4:]

        # Out-of-bounds range -> 416.
        r_bad = alice.get(f"/api/clips/{clip_id}/file", headers={"Range": "bytes=500-600"})
        assert r_bad.status_code == 416
        assert r_bad.headers["content-range"] == "bytes */256"

        # Download flag sets safe ASCII filename from headline.
        dl = alice.get(f"/api/clips/{clip_id}/file?download=1")
        assert dl.status_code == 200
        assert 'filename="Wild-Hook-100.mp4"' in dl.headers["content-disposition"]

        srt = alice.get(f"/api/clips/{clip_id}/srt?download=1")
        assert srt.status_code == 200
        assert 'filename="Wild-Hook-100.srt"' in srt.headers["content-disposition"]

        thumb = alice.get(f"/api/clips/{clip_id}/thumbnail?download=1")
        assert thumb.status_code == 200
        assert 'filename="Wild-Hook-100.jpg"' in thumb.headers["content-disposition"]

        # No static /data/ exposure exists.
        assert alice.get(f"/data/videos/{vid_id}/preview.mp4").status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
