from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import uploads as uploads_api
from app.api.deps import get_uploads_dir, get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app


def _make_video(output: Path, *, with_audio: bool = True) -> Path:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=1:size=320x240:rate=24",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", "sine=frequency=440:duration=1"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac"])
    cmd.append(str(output))
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, shell=False)
    assert res.returncode == 0, res.stderr
    return output


def _login_client(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_chunked_upload_resume_ownership_and_complete(tmp_path: Path, monkeypatch) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "password-1")
    create_user(engine, "bob", "password-2")
    uploads_dir = tmp_path / "uploads"
    videos_dir = tmp_path / "videos"
    login_rate_limiter.reset()

    # Use tiny chunk size so a 1s real MP4 splits across multiple chunks.
    monkeypatch.setattr(uploads_api, "CHUNK_SIZE_BYTES", 4096)
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_uploads_dir] = lambda: uploads_dir
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    try:
        video_bytes = _make_video(tmp_path / "talk.mp4").read_bytes()
        assert len(video_bytes) > 4096
        csrf = {CSRF_HEADER_NAME: "1"}

        alice = _login_client("alice", "password-1")
        bob = _login_client("bob", "password-2")

        # Oversized (>4GB) rejected.
        too_big = alice.post(
            "/api/uploads",
            json={"file_name": "huge.mp4", "size": 5 * 1024**3},
            headers=csrf,
        )
        assert too_big.status_code == 413

        # Start upload (filename traversal stripped cleanly).
        start = alice.post(
            "/api/uploads",
            json={"file_name": "../../evil/my video.mp4", "size": len(video_bytes)},
            headers=csrf,
        )
        assert start.status_code == 201
        info = start.json()
        upload_id = info["id"]
        total_chunks = info["total_chunks"]
        assert info["file_name"] == "my video.mp4"
        assert total_chunks >= 2

        # Another user cannot read, write, or complete Alice's upload (404).
        assert bob.get(f"/api/uploads/{upload_id}").status_code == 404
        assert bob.put(f"/api/uploads/{upload_id}/0", content=b"x", headers=csrf).status_code == 404
        assert (
            bob.post(
                f"/api/uploads/{upload_id}/complete",
                json={"rights_confirmed": True},
                headers=csrf,
            ).status_code
            == 404
        )

        # Upload first chunk, confirm GET /api/uploads/{id} supports resume.
        c0 = video_bytes[:4096]
        assert alice.put(f"/api/uploads/{upload_id}/0", content=c0, headers=csrf).status_code == 200
        assert alice.get(f"/api/uploads/{upload_id}").json()["received_chunks"] == [0]

        # Completing while chunks are missing returns 400.
        incomplete = alice.post(
            f"/api/uploads/{upload_id}/complete",
            json={"rights_confirmed": True},
            headers=csrf,
        )
        assert incomplete.status_code == 400
        assert incomplete.json()["error"]["code"] == "incomplete_upload"

        # Upload remaining chunks.
        for idx in range(1, total_chunks):
            piece = video_bytes[idx * 4096 : (idx + 1) * 4096]
            r = alice.put(f"/api/uploads/{upload_id}/{idx}", content=piece, headers=csrf)
            assert r.status_code == 200

        # Rights checkbox required.
        no_rights = alice.post(
            f"/api/uploads/{upload_id}/complete",
            json={"rights_confirmed": False},
            headers=csrf,
        )
        assert no_rights.status_code == 400

        # Complete joins chunks, probes media, creates Video + queued Job, cleans temp chunks.
        done = alice.post(
            f"/api/uploads/{upload_id}/complete",
            json={
                "title": "My Upload",
                "clip_count": 4,
                "length_choice": "short",
                "style": "clean",
                "rights_confirmed": True,
            },
            headers=csrf,
        )
        assert done.status_code == 201
        vid_id = done.json()["video_id"]
        assert done.json()["status"] == "waiting"
        assert (videos_dir / vid_id / "source.mp4").read_bytes() == video_bytes
        assert not (uploads_dir / upload_id).exists()
        assert alice.get(f"/api/uploads/{upload_id}").status_code == 404

        # Silent video fails probe validation and cleans up its video folder.
        silent_bytes = _make_video(tmp_path / "silent.mp4", with_audio=False).read_bytes()
        s_init = alice.post(
            "/api/uploads",
            json={"file_name": "silent.mp4", "size": len(silent_bytes)},
            headers=csrf,
        ).json()
        sid = s_init["id"]
        for idx in range(s_init["total_chunks"]):
            piece = silent_bytes[idx * 4096 : (idx + 1) * 4096]
            assert alice.put(f"/api/uploads/{sid}/{idx}", content=piece, headers=csrf).status_code == 200
        s_done = alice.post(
            f"/api/uploads/{sid}/complete",
            json={"rights_confirmed": True},
            headers=csrf,
        )
        assert s_done.status_code == 400
        assert s_done.json()["error"]["message"] == "This file has no sound."
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
