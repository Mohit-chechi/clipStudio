from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession
from sqlmodel import select

from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Job, Video


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    r = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert r.status_code == 200
    return client


def test_videos_crud_retry_transcript_export_and_isolation(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    create_user(engine, "alice", "password-1")
    create_user(engine, "bob", "password-2")
    login_rate_limiter.reset()

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        alice = _login("alice", "password-1")
        bob = _login("bob", "password-2")

        # Reject missing rights checkbox and invalid URL.
        assert (
            alice.post(
                "/api/videos",
                json={"source_url": "https://youtu.be/jNQXAC9IVRw", "rights_confirmed": False},
                headers=csrf,
            ).status_code
            == 400
        )
        assert (
            alice.post(
                "/api/videos",
                json={"source_url": "http://example.com/nope", "rights_confirmed": True},
                headers=csrf,
            ).status_code
            == 400
        )

        # Create valid YouTube project.
        created = alice.post(
            "/api/videos",
            json={
                "source_url": "https://youtu.be/jNQXAC9IVRw",
                "title": "My Video!",
                "clip_count": 3,
                "length_choice": "short",
                "style": "bold_pop",
                "rights_confirmed": True,
            },
            headers=csrf,
        )
        assert created.status_code == 201
        vid = created.json()["video"]["id"]
        assert created.json()["video"]["source_url"] == "https://www.youtube.com/watch?v=jNQXAC9IVRw"
        assert len(alice.get("/api/videos").json()["videos"]) == 1

        # Bob sees nothing and gets 404 on every endpoint for Alice's video.
        assert bob.get("/api/videos").json()["videos"] == []
        assert bob.get(f"/api/videos/{vid}").status_code == 404
        assert bob.get(f"/api/videos/{vid}/clips").status_code == 404
        assert bob.get(f"/api/videos/{vid}/transcript").status_code == 404
        assert bob.post(f"/api/videos/{vid}/retry", headers=csrf).status_code == 404
        assert bob.post(f"/api/videos/{vid}/export", json={}, headers=csrf).status_code == 404
        assert bob.delete(f"/api/videos/{vid}", headers=csrf).status_code == 404

        # Retry rejected while waiting; works after marking failed.
        assert alice.post(f"/api/videos/{vid}/retry", headers=csrf).status_code == 400
        with DBSession(engine) as db:
            vrow = db.get(Video, vid)
            assert vrow is not None
            vrow.status = "failed"
            db.add(vrow)
            jrow = db.exec(select(Job).where(Job.video_id == vid)).first()
            assert jrow is not None
            jrow.status = "failed"
            jrow.attempts = 3
            jrow.error = "Oops"
            db.add(jrow)
            db.commit()
        retried = alice.post(f"/api/videos/{vid}/retry", headers=csrf)
        assert retried.status_code == 200
        assert retried.json()["video"]["status"] == "waiting"
        assert retried.json()["job"]["status"] == "queued"
        assert retried.json()["job"]["attempts"] == 0

        # Seed transcript + 1 approved clip + 1 rejected clip on disk & DB.
        vdir = videos_dir / vid
        cdir = vdir / "clips" / "c1"
        cdir.mkdir(parents=True)
        (vdir / "transcript.json").write_text(
            json.dumps(
                {
                    "words": [
                        {"i": 0, "start": 0.1, "end": 0.4, "text": "Hello", "probability": 0.9},
                        {"i": 1, "start": 0.4, "end": 0.8, "text": "world.", "probability": 0.9},
                    ]
                }
            ),
            encoding="utf-8",
        )
        (cdir / "clip.mp4").write_bytes(b"fake-mp4")
        (cdir / "captions.srt").write_text("1\n00:00:00,100 --> 00:00:00,800\nHello world.\n", encoding="utf-8")
        (cdir / "thumbnail.jpg").write_bytes(b"fake-jpg")

        with DBSession(engine) as db:
            db.add(
                Clip(
                    id="c1",
                    video_id=vid,
                    start=0.0,
                    end=30.0,
                    headline="Top/Hook: Win?",
                    reason="Sharp start.",
                    description="Watch this.",
                    hashtags=json.dumps(["#a", "#b", "#c"]),
                    hook=90,
                    pacing=80.0,
                    engagement=85,
                    score=86.0,
                    decision="approved",
                    file_path=f"{vid}/clips/c1/clip.mp4",
                    srt_path=f"{vid}/clips/c1/captions.srt",
                    thumb_path=f"{vid}/clips/c1/thumbnail.jpg",
                )
            )
            db.add(
                Clip(
                    id="c2",
                    video_id=vid,
                    start=35.0,
                    end=65.0,
                    headline="Skip me",
                    score=40.0,
                    decision="rejected",
                )
            )
            db.commit()

        tr = alice.get(f"/api/videos/{vid}/transcript")
        assert tr.status_code == 200
        assert len(tr.json()["words"]) == 2
        assert len(tr.json()["sentences"]) == 1

        clips = alice.get(f"/api/videos/{vid}/clips").json()["clips"]
        assert [c["id"] for c in clips] == ["c1", "c2"]
        assert alice.get("/api/videos").json()["videos"][0]["cover_clip_id"] == "c1"
        assert alice.get(f"/api/videos/{vid}").json()["video"]["cover_clip_id"] == "c1"

        # Cancel requires owner and flips queued/running job -> cancelled, video -> failed.
        with DBSession(engine) as db:
            jrow = db.exec(select(Job).where(Job.video_id == vid, Job.type == "process_video")).first()
            assert jrow is not None
            jrow.status = "running"
            db.add(jrow)
            db.commit()
        assert bob.post(f"/api/videos/{vid}/cancel", headers=csrf).status_code == 404
        cancelled = alice.post(f"/api/videos/{vid}/cancel", headers=csrf)
        assert cancelled.status_code == 200
        assert cancelled.json()["job"]["status"] == "cancelled"
        assert cancelled.json()["video"]["status"] == "failed"
        assert alice.post(f"/api/videos/{vid}/cancel", headers=csrf).status_code == 400

        # Export defaults to approved clips only and uses safe filenames.
        exp = alice.post(f"/api/videos/{vid}/export", json={}, headers=csrf)
        assert exp.status_code == 200
        assert exp.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(exp.content)) as zf:
            names = sorted(zf.namelist())
            assert names == [
                "01-Top-Hook-Win.jpg",
                "01-Top-Hook-Win.mp4",
                "01-Top-Hook-Win.srt",
                "01-Top-Hook-Win.txt",
                "posting.txt",
            ]
            assert "Watch this." in zf.read("01-Top-Hook-Win.txt").decode("utf-8")

        # Delete removes DB rows and folder on disk.
        assert alice.delete(f"/api/videos/{vid}", headers=csrf).status_code == 200
        assert not vdir.exists()
        assert alice.get(f"/api/videos/{vid}").status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
