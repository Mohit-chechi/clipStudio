from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session as DBSession

from app.api import clips as clips_api
from app.api.deps import get_videos_dir
from app.auth import CSRF_HEADER_NAME, create_user, login_rate_limiter
from app.db import create_db_engine, get_engine, init_db
from app.main import app
from app.models import Clip, Video
from app.pipeline.text import safe_edits
from app.pipeline.transcribe import Word, save_transcript, transcribe_audio


def _login(username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post(
        "/api/login",
        json={"username": username, "password": password},
        headers={CSRF_HEADER_NAME: "1"},
    )
    assert resp.status_code == 200
    return client


def test_safe_edits_filters_risky_rewrites_and_rejects_count_mismatch() -> None:
    old = {0: "helllo", 1: "Chitkara", 2: "world", 3: "unchanged"}
    new = ["hello", "completelydifferent", "worlld", "unchanged"]
    result = safe_edits(old, new)
    assert result == {"0": "hello", "2": "worlld"}

    with pytest.raises(ValueError, match="number of words"):
        safe_edits(old, ["hello", "world"])


def test_custom_words_endpoint_and_hotwords_forwarded(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    create_user(engine, "alice", "alice-pass-1")
    login_rate_limiter.reset()
    app.dependency_overrides[get_engine] = lambda: engine
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = _login("alice", "alice-pass-1")
        assert alice.get("/api/words").json() == {"custom_words": ""}

        saved = alice.patch(
            "/api/words",
            json={"custom_words": " Chitkara ,  Raj Shamani , , DSA "},
            headers=csrf,
        )
        assert saved.status_code == 200
        assert saved.json() == {"custom_words": "Chitkara, Raj Shamani, DSA"}
        assert alice.get("/api/words").json() == {"custom_words": "Chitkara, Raj Shamani, DSA"}

        too_many = ", ".join(f"w{i}" for i in range(51))
        bad = alice.patch("/api/words", json={"custom_words": too_many}, headers=csrf)
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "too_many_words"
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()

    # Verify hotwords parameter is forwarded to model.transcribe when provided.
    fake_audio = tmp_path / "audio.wav"
    fake_audio.write_bytes(b"RIFF")
    seen_kwargs: dict[str, object] = {}

    class _FakeModel:
        def transcribe(self, _path: str, **kw):
            seen_kwargs.update(kw)

            class _Info:
                duration = 1.0
                language = "en"

            return [], _Info()

    transcribe_audio(
        fake_audio,
        model_factory=lambda *_a: _FakeModel(),
        hotwords="Chitkara, DSA",
    )
    assert seen_kwargs.get("hotwords") == "Chitkara, DSA"


def test_fix_spelling_and_find_replace_endpoints(tmp_path: Path, monkeypatch) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    videos_dir = tmp_path / "videos"
    init_db(engine)
    alice_user = create_user(engine, "alice", "alice-pass-1")
    create_user(engine, "bob", "bob-pass-2")
    login_rate_limiter.reset()

    with DBSession(engine) as db:
        alice_user.custom_words = "Chitkara, DSA"
        db.add(alice_user)
        video = Video(
            user_id=alice_user.id,
            source_type="upload",
            title="Lecture",
            duration=60.0,
            status="ready",
            rights_confirmed=True,
        )
        db.add(video)
        db.flush()
        clip1 = Clip(video_id=video.id, start=0.0, end=25.0, headline="One")
        clip2 = Clip(video_id=video.id, start=25.0, end=50.0, headline="Two")
        db.add_all([clip1, clip2])
        db.commit()
        vid, c1id, c2id = video.id, clip1.id, clip2.id

    words = [
        Word(i=0, start=0.0, end=1.0, text="helllo", probability=0.9),
        Word(i=1, start=1.0, end=2.0, text="chitkera", probability=0.8),
        Word(i=2, start=2.0, end=3.0, text="banana", probability=0.95),
        Word(i=3, start=26.0, end=27.0, text="Chitkera.", probability=0.85),
    ]
    save_transcript(videos_dir / vid, words)

    seen_custom: list[str] = []

    class _FakeGemini:
        def fix_spelling(self, in_words, *, custom_words: str = ""):
            seen_custom.append(custom_words)
            assert in_words == ["helllo", "chitkera", "banana"]
            return ["hello", "Chitkara", "completelydifferent"]

    monkeypatch.setattr(clips_api, "GeminiClipProvider", _FakeGemini)
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_videos_dir] = lambda: videos_dir
    csrf = {CSRF_HEADER_NAME: "1"}
    try:
        alice = _login("alice", "alice-pass-1")
        bob = _login("bob", "bob-pass-2")

        # W1: returns safe suggestions only, does not mutate DB automatically.
        resp = alice.post(f"/api/clips/{c1id}/fix-spelling", headers=csrf)
        assert resp.status_code == 200
        assert seen_custom == ["Chitkara, DSA"]
        assert resp.json()["changes"] == [
            {"i": 0, "old": "helllo", "new": "hello"},
            {"i": 1, "old": "chitkera", "new": "Chitkara"},
        ]
        # Bob blocked with 404.
        assert bob.post(f"/api/clips/{c1id}/fix-spelling", headers=csrf).status_code == 404

        # W3: preview does not mutate, apply updates both clips case-insensitively.
        prev = alice.post(
            f"/api/videos/{vid}/replace-words",
            json={"find": "chitkera", "replace": "Chitkara", "preview": True},
            headers=csrf,
        )
        assert prev.status_code == 200
        assert prev.json() == {"count": 2, "clips_affected": 2, "applied": False}

        with DBSession(engine) as db:
            assert json.loads(db.get(Clip, c1id).caption_edits) == {}

        applied = alice.post(
            f"/api/videos/{vid}/replace-words",
            json={"find": "chitkera", "replace": "Chitkara", "preview": False},
            headers=csrf,
        )
        assert applied.status_code == 200
        assert applied.json() == {"count": 2, "clips_affected": 2, "applied": True}

        with DBSession(engine) as db:
            assert json.loads(db.get(Clip, c1id).caption_edits) == {"1": "Chitkara"}
            assert json.loads(db.get(Clip, c2id).caption_edits) == {"3": "Chitkara."}

        assert bob.post(
            f"/api/videos/{vid}/replace-words",
            json={"find": "hello", "replace": "hi", "preview": True},
            headers=csrf,
        ).status_code == 404
    finally:
        login_rate_limiter.reset()
        app.dependency_overrides.clear()
        engine.dispose()
