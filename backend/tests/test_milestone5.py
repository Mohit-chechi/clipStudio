from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api import clips as clips_api
from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Job, Video
from app.worker import scan_inbox_folder


def _login(username: str, password: str) -> TestClient:
    c = TestClient(app)
    assert (
        c.post(
            "/api/login",
            json={"username": username, "password": password},
            headers={CSRF_HEADER_NAME: "1"},
        ).status_code
        == 200
    )
    return c


def _make_video_file(path: Path) -> None:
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
            "color=c=0x112233:s=320x180:r=30:d=1.0",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.0",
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


def test_storage_cleanup_post_kit_and_zip_posting_txt(tmp_path: Path, monkeypatch) -> None:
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
            title="Storage Demo",
            duration=30.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip = Clip(
            video_id=video.id,
            start=0.0,
            end=30.0,
            headline="Clip One",
            description="Great line",
            hashtags='["#one","#two","#three"]',
            decision="approved",
            score=85.0,
            file_path=f"{video.id}/clips/c1/clip.mp4",
        )
        db.add(clip)
        db.commit()
        vid, cid = video.id, clip.id

    vdir = videos_dir / vid
    cdir = vdir / "clips" / "c1"
    cdir.mkdir(parents=True)
    (vdir / "source.mp4").write_bytes(b"s" * 2048)
    (cdir / "clip.mp4").write_bytes(b"c" * 1024)

    class _FakeGemini:
        def generate_post_kit(self, **_kw):
            return {
                "youtube_title": "YT Title",
                "youtube_description": "YT Desc",
                "instagram_caption": "IG Cap",
                "linkedin_post": "LI Post",
            }

    monkeypatch.setattr(clips_api, "GeminiClipProvider", _FakeGemini)
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = _login("alice", "alice-pass-1")
        bob = _login("bob", "bob-pass-2")

        # P1: storage lists only owned projects and frees only source.*
        st = alice.get("/api/storage").json()
        assert st["source_bytes"] == 2048
        assert st["total_bytes"] == 3072
        assert bob.get("/api/storage").json()["projects"] == []
        assert bob.post(f"/api/videos/{vid}/cleanup-source", headers=csrf).status_code == 404

        freed = alice.post(f"/api/videos/{vid}/cleanup-source", headers=csrf).json()
        assert freed == {"freed_bytes": 2048}
        assert not (vdir / "source.mp4").exists()
        assert (cdir / "clip.mp4").exists()

        # P5: post kit + posting.txt inside ZIP
        kit = alice.post(f"/api/clips/{cid}/post-kit", headers=csrf)
        assert kit.status_code == 200
        assert kit.json()["youtube_title"] == "YT Title"
        assert bob.post(f"/api/clips/{cid}/post-kit", headers=csrf).status_code == 404

        zresp = alice.post(f"/api/videos/{vid}/export", json={}, headers=csrf)
        assert zresp.status_code == 200
        zip_file = tmp_path / "out.zip"
        zip_file.write_bytes(zresp.content)
        with zipfile.ZipFile(zip_file) as zf:
            assert "posting.txt" in zf.namelist()
            assert "Clip One" in zf.read("posting.txt").decode("utf-8")
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()


def test_inbox_watcher_waits_for_stability_ingests_valid_and_moves_bad(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "alice-pass-1")
    inbox = tmp_path / "inbox"
    videos_dir = tmp_path / "videos"
    inbox.mkdir()

    good = inbox / "valid.mp4"
    _make_video_file(good)
    bad = inbox / "broken.mp4"
    bad.write_bytes(b"not-a-video")

    seen: dict[str, tuple[int, float]] = {}
    assert scan_inbox_folder(engine, inbox, videos_dir, seen=seen, now=10.0) == 0
    assert scan_inbox_folder(engine, inbox, videos_dir, seen=seen, now=25.0) == 0
    assert scan_inbox_folder(engine, inbox, videos_dir, seen=seen, now=41.0) == 1

    assert not good.exists()
    assert (inbox / "failed" / "broken.mp4").is_file()
    with DBSession(engine) as db:
        videos = list(db.exec(select(Video)).all())
        jobs = list(db.exec(select(Job)).all())
    assert len(videos) == 1 and videos[0].title == "valid"
    assert len(jobs) == 1 and jobs[0].type == "process_video"
    engine.dispose()
