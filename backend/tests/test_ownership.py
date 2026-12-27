from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session as DBSession

from app.api.deps import get_uploads_dir, get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Post, SavedLook, Upload, Video

PUBLIC_ROUTES = {
    ("GET", "/api/health"),
    ("POST", "/api/login"),
    ("POST", "/api/logout"),
}


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_every_api_route_requires_auth_except_public_ones(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    app.dependency_overrides[get_engine] = lambda: engine
    try:
        client = TestClient(app)
        csrf = {CSRF_HEADER_NAME: "1"}
        checked = 0
        for route_path, operations in app.openapi()["paths"].items():
            if not route_path.startswith("/api/"):
                continue
            path = (
                route_path.replace("{upload_id}", "u1")
                .replace("{video_id}", "v1")
                .replace("{clip_id}", "c1")
                .replace("{post_id}", "p1")
                .replace("{frame_name}", "frame_1.jpg")
                .replace("{look_id}", "l1")
                .replace("{chunk}", "0")
            )
            for method_lower in sorted(operations.keys()):
                method = method_lower.upper()
                if method in ("HEAD", "OPTIONS") or (method, route_path) in PUBLIC_ROUTES:
                    continue
                resp = client.request(method, path, headers=csrf)
                assert resp.status_code == 401, (
                    f"{method} {route_path} returned {resp.status_code} without auth"
                )
                assert resp.json()["error"]["code"] == "unauthorized"
                checked += 1
        assert checked >= 15
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_cross_user_cannot_read_change_or_delete_other_users_data(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    uploads_dir = tmp_path / "uploads"
    videos_dir = tmp_path / "videos"
    init_db(engine)
    alice_user = create_user(engine, "alice", "alice-pass-1")
    bob_user = create_user(engine, "bob", "bob-pass-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        upload = Upload(
            user_id=alice_user.id,
            file_name="alice.mp4",
            size=1024,
            received_chunks="[]",
        )
        alice_video = Video(
            user_id=alice_user.id,
            source_type="upload",
            title="Alice Project",
            duration=60.0,
            status="failed",
            rights_confirmed=True,
        )
        bob_video = Video(
            user_id=bob_user.id,
            source_type="upload",
            title="Bob Project",
            duration=60.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add_all([upload, alice_video, bob_video])
        db.flush()
        alice_clip = Clip(
            video_id=alice_video.id,
            start=0.0,
            end=30.0,
            headline="Alice Secret Clip",
            decision="approved",
            score=90.0,
            file_path=f"{alice_video.id}/clips/a/clip.mp4",
        )
        db.add(alice_clip)
        db.flush()
        alice_post = Post(
            clip_id=alice_clip.id,
            user_id=alice_user.id,
            title="Alice Scheduled Post",
            status="draft",
        )
        alice_look = SavedLook(
            user_id=alice_user.id,
            name="Alice Preset",
            style="bold_pop",
        )
        db.add_all([alice_post, alice_look])
        db.commit()
        uid, avid, bvid, acid, apid, alid = (
            upload.id,
            alice_video.id,
            bob_video.id,
            alice_clip.id,
            alice_post.id,
            alice_look.id,
        )

    vdir = videos_dir / avid
    fdir = vdir / "clips" / acid / "frames"
    fdir.mkdir(parents=True)
    (vdir / "transcript.json").write_text(json.dumps({"words": []}), encoding="utf-8")
    Image.new("RGB", (320, 180), (10, 20, 30)).save(fdir / "frame_1.jpg", format="JPEG")

    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_uploads_dir] = lambda: uploads_dir
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        csrf = {CSRF_HEADER_NAME: "1"}
        bob = _login("bob", "bob-pass-2")

        # Every single resource action by Bob on Alice's records must return 404 not_found.
        checks = [
            bob.get(f"/api/uploads/{uid}"),
            bob.put(f"/api/uploads/{uid}/0", content=b"evil", headers=csrf),
            bob.post(f"/api/uploads/{uid}/complete", json={"rights_confirmed": True}, headers=csrf),
            bob.get(f"/api/videos/{avid}"),
            bob.delete(f"/api/videos/{avid}", headers=csrf),
            bob.post(f"/api/videos/{avid}/retry", headers=csrf),
            bob.get(f"/api/videos/{avid}/clips"),
            bob.get(f"/api/videos/{avid}/transcript"),
            bob.post(f"/api/videos/{avid}/export", json={}, headers=csrf),
            bob.patch(f"/api/clips/{acid}", json={"headline": "Hacked"}, headers=csrf),
            bob.post(f"/api/clips/{acid}/render", headers=csrf),
            bob.get(f"/api/clips/{acid}/frames"),
            bob.get(f"/api/clips/{acid}/frames/frame_1.jpg"),
            bob.post(
                f"/api/clips/{acid}/thumbnail",
                json={"frame_name": "frame_1.jpg", "line1": "HACKED"},
                headers=csrf,
            ),
            bob.post("/api/posts", json={"clip_id": acid, "title": "Steal"}, headers=csrf),
            bob.patch(f"/api/posts/{apid}", json={"title": "Hacked"}, headers=csrf),
            bob.delete(f"/api/posts/{apid}", headers=csrf),
            bob.delete(f"/api/looks/{alid}", headers=csrf),
        ]
        for resp in checks:
            assert resp.status_code == 404, f"{resp.request.method} {resp.request.url} -> {resp.status_code}"
            assert resp.json()["error"]["code"] == "not_found"

        # Passing Alice's clip_id inside Bob's own export request leaks nothing.
        sneaky_export = bob.post(
            f"/api/videos/{bvid}/export",
            json={"clip_ids": [acid]},
            headers=csrf,
        )
        assert sneaky_export.status_code == 400
        assert sneaky_export.json()["error"]["code"] == "no_clips_to_export"

        # Alice's DB records and files remain completely untouched.
        with DBSession(engine) as db:
            v_check = db.get(Video, avid)
            c_check = db.get(Clip, acid)
            p_check = db.get(Post, apid)
            assert v_check is not None and v_check.title == "Alice Project"
            assert c_check is not None and c_check.headline == "Alice Secret Clip"
            assert p_check is not None and p_check.title == "Alice Scheduled Post"
        assert (vdir / "transcript.json").exists()
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
