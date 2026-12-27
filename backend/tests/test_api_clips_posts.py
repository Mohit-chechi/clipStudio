from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session as DBSession

from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video
from app.worker import WorkerDeps, run_once


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    r = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert r.status_code == 200
    return client


def test_clips_and_posts_crud_thumbnail_rerender_and_isolation(tmp_path: Path) -> None:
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
            title="Test",
            duration=120.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip = Clip(
            video_id=video.id,
            start=10.0,
            end=45.0,
            headline="Original hook",
            score=80.0,
        )
        db.add(clip)
        db.commit()
        vid_id, clip_id = video.id, clip.id

    clip_dir = videos_dir / vid_id / "clips" / clip_id
    frames_dir = clip_dir / "frames"
    frames_dir.mkdir(parents=True)
    Image.new("RGB", (640, 360), (20, 40, 80)).save(frames_dir / "frame_1.jpg", format="JPEG")
    (videos_dir / vid_id / "transcript.json").write_text(
        json.dumps(
            {
                "words": [
                    {"i": 0, "start": 10.2, "end": 10.6, "text": "Wrong", "probability": 0.9}
                ]
            }
        ),
        encoding="utf-8",
    )

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        alice = _login("alice", "password-1")
        bob = _login("bob", "password-2")

        # Bob gets 404 on Alice's clip.
        assert bob.patch(f"/api/clips/{clip_id}", json={"decision": "approved"}, headers=csrf).status_code == 404
        assert bob.post(f"/api/clips/{clip_id}/render", headers=csrf).status_code == 404
        assert bob.get(f"/api/clips/{clip_id}/frames").status_code == 404
        assert bob.get(f"/api/clips/{clip_id}/frames/frame_1.jpg").status_code == 404
        assert (
            bob.post(
                f"/api/clips/{clip_id}/thumbnail",
                json={"frame_name": "frame_1.jpg", "line1": "HI"},
                headers=csrf,
            ).status_code
            == 404
        )

        # Trim outside 20..90s rejected cleanly.
        assert (
            alice.patch(f"/api/clips/{clip_id}", json={"start": 10.0, "end": 20.0}, headers=csrf).status_code
            == 400
        )

        # Valid patch saves caption edits, framing, style, decision.
        patched = alice.patch(
            f"/api/clips/{clip_id}",
            json={
                "start": 12.0,
                "end": 48.0,
                "headline": "Fixed hook",
                "style": "boxed",
                "caption_position": "middle",
                "caption_edits": {"0": "Right"},
                "crop_mode": "manual",
                "crop_x": 0.25,
                "decision": "approved",
            },
            headers=csrf,
        )
        assert patched.status_code == 200
        c_data = patched.json()["clip"]
        assert c_data["caption_edits"] == {"0": "Right"}
        assert c_data["decision"] == "approved"

        # Frames list & serve + safe traversal block.
        fl = alice.get(f"/api/clips/{clip_id}/frames").json()["frames"]
        assert [f["name"] for f in fl] == ["frame_1.jpg"]
        assert alice.get(f"/api/clips/{clip_id}/frames/frame_1.jpg").status_code == 200
        assert alice.get(f"/api/clips/{clip_id}/frames/..%2F..%2Ftranscript.json").status_code == 404
        assert alice.get(f"/api/clips/{clip_id}/frames/../../transcript.json").status_code in (404, 405)

        # Thumbnail render produces real 1080x1920 JPG and bumps version.
        th = alice.post(
            f"/api/clips/{clip_id}/thumbnail",
            json={
                "frame_name": "frame_1.jpg",
                "line1": "LINE ONE",
                "line2": "LINE TWO",
                "line1_color": "#FFFFFF",
                "line2_color": "#FFD60A",
                "position": "top",
            },
            headers=csrf,
        )
        assert th.status_code == 200
        assert th.json()["clip"]["version"] == 2
        assert (clip_dir / "thumbnail.jpg").exists()

        # Capture custom moment as frame_9.jpg (validates bounds, ownership, and cleans temp clip).
        assert bob.post(f"/api/clips/{clip_id}/frame", json={"time": 1.0}, headers=csrf).status_code == 404
        assert alice.post(f"/api/clips/{clip_id}/frame", json={"time": 99.0}, headers=csrf).status_code == 400

        import subprocess

        work_mp4 = videos_dir / vid_id / "work.mp4"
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
                "color=c=blue:s=320x180:d=1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(work_mp4),
            ],
            check=True,
            shell=False,
        )
        import shutil

        import app.api.clips as clips_api

        orig_renderer = clips_api.render_tracked_vertical
        clips_api.render_tracked_vertical = lambda w, _s, _e, out, **_kw: shutil.copy2(w, out) and out
        try:
            cap_resp = alice.post(
                f"/api/clips/{clip_id}/frame",
                json={"time": 0.2},
                headers=csrf,
            )
        finally:
            clips_api.render_tracked_vertical = orig_renderer
        assert cap_resp.status_code == 200
        assert cap_resp.json()["frame"]["name"] == "frame_9.jpg"
        assert (frames_dir / "frame_9.jpg").exists()
        assert not (clip_dir / "frame_capture.tmp.mp4").exists()

        # Re-render job applies caption edits without mutating transcript.json and bumps version.
        queued = alice.post(f"/api/clips/{clip_id}/render", headers=csrf)
        assert queued.status_code == 202
        captured_words: list[str] = []

        def _fake_ass(words, _s, _e, out: Path, **_kw) -> Path:
            captured_words.extend(w.text for w in words)
            out.write_text("ass", encoding="utf-8")
            return out

        deps = WorkerDeps(
            videos_dir=videos_dir,
            render_tracked_vertical=lambda _w, _s, _e, out, **_kw: out.write_bytes(b"raw") and out,
            write_ass_captions=_fake_ass,
            burn_in_captions=lambda _i, _a, out: out.write_bytes(b"mp4") and out,
            normalize_loudness=lambda _src, out: out.write_bytes(b"norm") and out,
            write_srt_captions=lambda _w, _s, _e, out: out.write_text("srt", encoding="utf-8") and out,
            select_best_frames=lambda *_a, **_kw: [SimpleNamespace(path=frames_dir / "frame_1.jpg")],
        )
        assert run_once(engine, deps=deps) is True
        assert captured_words == ["Right"]
        assert "Wrong" in (videos_dir / vid_id / "transcript.json").read_text(encoding="utf-8")
        with DBSession(engine) as db:
            refreshed = db.get(Clip, clip_id)
            assert refreshed is not None and refreshed.version == 3

        # Posts CRUD + 15-minute-ahead rule + cross-user isolation.
        assert bob.post("/api/posts", json={"clip_id": clip_id, "title": "Steal"}, headers=csrf).status_code == 404

        too_soon = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
        assert (
            alice.post(
                "/api/posts",
                json={"clip_id": clip_id, "title": "Too soon", "publish_at": too_soon},
                headers=csrf,
            ).status_code
            == 400
        )

        later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
        created_post = alice.post(
            "/api/posts",
            json={
                "clip_id": clip_id,
                "title": "My Short",
                "description": "Desc",
                "made_for_kids": False,
                "publish_at": later,
            },
            headers=csrf,
        )
        assert created_post.status_code == 201
        post_id = created_post.json()["post"]["id"]
        assert created_post.json()["post"]["status"] == "draft"
        assert len(alice.get("/api/posts").json()["posts"]) == 1
        assert bob.get("/api/posts").json()["posts"] == []
        assert bob.patch(f"/api/posts/{post_id}", json={"title": "Nope"}, headers=csrf).status_code == 404
        assert bob.delete(f"/api/posts/{post_id}", headers=csrf).status_code == 404

        upd = alice.patch(
            f"/api/posts/{post_id}",
            json={"title": "Updated Short", "status": "cancelled"},
            headers=csrf,
        )
        assert upd.status_code == 200
        assert upd.json()["post"]["status"] == "cancelled"
        assert alice.delete(f"/api/posts/{post_id}", headers=csrf).status_code == 200
        assert alice.get("/api/posts").json()["posts"] == []
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
