from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlmodel import Session as DBSession

from app.auth import create_user
from app.db import create_db_engine, init_db
from app.models import Clip, Job, Post, Video, YouTubeAccount
from app.providers.youtube import TokenBundle, YouTubeError, encrypt_token
from app.worker import WorkerDeps, run_once


class _FakeYouTubeUploader:
    def __init__(self, *, fail_invalid_grant: bool = False) -> None:
        self.fail_invalid_grant = fail_invalid_grant
        self.init_calls: list[dict] = []
        self.upload_calls: list[str] = []

    def refresh_access_token(self, **_kw) -> TokenBundle:
        if self.fail_invalid_grant:
            raise YouTubeError("invalid_grant", "Reconnect YouTube")
        return TokenBundle(
            access_token="fresh-token",
            refresh_token="refresh-1",
            expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        )

    def start_resumable_upload(self, **kwargs) -> str:
        self.init_calls.append(kwargs)
        return "https://upload.example/resumable/abc123"

    def upload_file_resumable(self, *, upload_url: str, file_path: Path) -> str:
        assert file_path.exists()
        self.upload_calls.append(upload_url)
        return "yt_vid_999"


def test_publish_post_job_uploads_private_scheduled_and_blocks_double_post(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app import worker as worker_mod

    monkeypatch.setattr(worker_mod.settings, "google_client_id", "cid")
    monkeypatch.setattr(worker_mod.settings, "google_client_secret", "csecret")
    monkeypatch.setattr(worker_mod.settings, "token_key", "tok-key")

    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    try:
        user = create_user(engine, "alice", "password-1")
        publish_at = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
        with DBSession(engine) as db:
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="YT Test",
                status="ready",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            clip = Clip(
                video_id=video.id,
                start=0.0,
                end=30.0,
                headline="Short #1",
                file_path=f"{video.id}/clips/c1/clip.mp4",
            )
            db.add(clip)
            db.flush()
            post = Post(
                clip_id=clip.id,
                user_id=user.id,
                title="Scheduled Short",
                description="Hello YouTube",
                made_for_kids=False,
                publish_at=publish_at,
                status="draft",
            )
            acct = YouTubeAccount(
                user_id=user.id,
                channel_name="Alice",
                encrypted_access_token=encrypt_token("valid-tok", "tok-key"),
                encrypted_refresh_token=encrypt_token("refresh-1", "tok-key"),
                token_expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            )
            job1 = Job(video_id=video.id, clip_id=clip.id, type="publish_post", status="queued")
            db.add_all([post, acct, job1])
            db.commit()
            vid_id, clip_id, post_id = video.id, clip.id, post.id

        mp4 = videos_dir / vid_id / "clips" / "c1" / "clip.mp4"
        mp4.parent.mkdir(parents=True)
        mp4.write_bytes(b"mp4-bytes")

        fake_yt = _FakeYouTubeUploader()
        deps = WorkerDeps(videos_dir=videos_dir, youtube_client=fake_yt)
        assert run_once(engine, deps=deps) is True
        assert len(fake_yt.init_calls) == 1
        assert fake_yt.init_calls[0]["publish_at_utc"] == publish_at
        assert fake_yt.upload_calls == ["https://upload.example/resumable/abc123"]

        with DBSession(engine) as db:
            p = db.get(Post, post_id)
            assert p is not None
            assert p.status == "scheduled"
            assert p.youtube_id == "yt_vid_999"
            assert p.upload_url == "https://upload.example/resumable/abc123"
            # Queue a duplicate publish_post job -> must NOT upload again!
            db.add(Job(video_id=vid_id, clip_id=clip_id, type="publish_post", status="queued"))
            db.commit()

        assert run_once(engine, deps=deps) is True
        assert len(fake_yt.init_calls) == 1
        assert len(fake_yt.upload_calls) == 1
    finally:
        engine.dispose()


def test_publish_post_marks_reconnect_on_invalid_grant(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app import worker as worker_mod

    monkeypatch.setattr(worker_mod.settings, "google_client_id", "cid")
    monkeypatch.setattr(worker_mod.settings, "google_client_secret", "csecret")
    monkeypatch.setattr(worker_mod.settings, "token_key", "tok-key")

    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    try:
        user = create_user(engine, "bob", "password-2")
        with DBSession(engine) as db:
            video = Video(
                user_id=user.id,
                source_type="upload",
                title="Expired",
                status="ready",
                rights_confirmed=True,
            )
            db.add(video)
            db.flush()
            clip = Clip(
                video_id=video.id,
                start=0.0,
                end=30.0,
                headline="Clip",
                file_path=f"{video.id}/clips/c1/clip.mp4",
            )
            db.add(clip)
            db.flush()
            post = Post(clip_id=clip.id, user_id=user.id, title="Short", status="draft")
            acct = YouTubeAccount(
                user_id=user.id,
                channel_name="Bob",
                encrypted_access_token=encrypt_token("old-tok", "tok-key"),
                encrypted_refresh_token=encrypt_token("expired-ref", "tok-key"),
                token_expires_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
            )
            job = Job(video_id=video.id, clip_id=clip.id, type="publish_post", status="queued")
            db.add_all([post, acct, job])
            db.commit()
            vid_id, post_id = video.id, post.id

        mp4 = videos_dir / vid_id / "clips" / "c1" / "clip.mp4"
        mp4.parent.mkdir(parents=True)
        mp4.write_bytes(b"mp4-bytes")

        fake_yt = _FakeYouTubeUploader(fail_invalid_grant=True)
        deps = WorkerDeps(videos_dir=videos_dir, youtube_client=fake_yt)
        assert run_once(engine, deps=deps) is True

        with DBSession(engine) as db:
            p = db.get(Post, post_id)
            assert p is not None and p.status == "failed" and p.error == "Reconnect YouTube"
    finally:
        engine.dispose()
