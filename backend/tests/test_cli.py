from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app import cli
from app.db import create_db_engine, init_db
from app.pipeline.select import ClipCandidate
from app.pipeline.transcribe import Sentence, TranscriptResult, Word
from app.providers.llm_base import FakeClipProvider


def _make_sample(output: Path, *, size: str = "640x360", duration: int = 1) -> Path:
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration}:size={size}:rate=24",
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
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, f"ffmpeg failed: {res.stderr}"
    return output


def test_cli_ingest_local_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample = _make_sample(tmp_path / "short.mp4", size="640x360", duration=1)
    videos_dir = tmp_path / "videos"
    monkeypatch.setattr(cli, "VIDEOS_DIR", videos_dir)

    code = cli.main(["ingest", str(sample)])
    out = capsys.readouterr().out

    assert code == 0
    assert "Ready!" in out
    assert "work.mp4" in out
    assert "preview.mp4" in out

    created = list(videos_dir.iterdir())
    assert len(created) == 1
    assert (created[0] / "source.mp4").exists()
    assert (created[0] / "work.mp4").exists()
    assert (created[0] / "preview.mp4").exists()


def test_cli_ingest_portrait_file_keeps_upright(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample = _make_sample(tmp_path / "portrait.mp4", size="1080x1920", duration=1)
    videos_dir = tmp_path / "videos"
    monkeypatch.setattr(cli, "VIDEOS_DIR", videos_dir)

    code = cli.main(["ingest", str(sample)])
    out = capsys.readouterr().out

    assert code == 0
    assert "1080x1920" in out


def test_cli_ingest_wrong_link_shows_plain_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    videos_dir = tmp_path / "videos"
    monkeypatch.setattr(cli, "VIDEOS_DIR", videos_dir)

    code = cli.main(["ingest", "http://example.com/not-youtube"])
    err = capsys.readouterr().err

    assert code == 1
    assert "https://" in err
    assert "Traceback" not in err


def test_cli_ingest_missing_file_shows_plain_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    videos_dir = tmp_path / "videos"
    monkeypatch.setattr(cli, "VIDEOS_DIR", videos_dir)

    code = cli.main(["ingest", str(tmp_path / "does-not-exist.mp4")])
    err = capsys.readouterr().err

    assert code == 1
    assert "This file could not be found." in err


def test_cli_run_end_to_end_pipeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sample = _make_sample(tmp_path / "talk.mp4", size="640x360", duration=2)
    videos_dir = tmp_path / "videos"
    monkeypatch.setattr(cli, "VIDEOS_DIR", videos_dir)

    words = [
        Word(i=0, start=0.1, end=0.5, text="Watch", probability=0.95),
        Word(i=1, start=0.5, end=1.0, text="this", probability=0.95),
        Word(i=2, start=1.0, end=1.6, text="now!", probability=0.95),
    ]
    sentences = [
        Sentence(id=0, start=0.1, end=1.6, text="Watch this now!", start_word_i=0, end_word_i=2)
    ]

    def _fake_transcribe(video_dir: Path, on_progress=None) -> TranscriptResult:
        if on_progress is not None:
            on_progress(100.0)
        tp = video_dir / "transcript.json"
        tp.write_text('{"words": []}', encoding="utf-8")
        return TranscriptResult(
            transcript_path=tp,
            words=words,
            sentences=sentences,
            duration=2.0,
            elapsed_seconds=0.1,
        )

    def _fake_select(*args, **kwargs) -> list[ClipCandidate]:
        return [
            ClipCandidate(
                start=0.0,
                end=1.8,
                headline="Why this trick works fast",
                reason="Clear punchy opening.",
                description="Quick test clip.",
                hashtags=["#test", "#clip", "#demo"],
                hook=85,
                engagement=80,
                start_sentence=0,
                end_sentence=0,
                score=83.0,
                pacing=84.0,
                wpm=150.0,
                wpm_score=100.0,
                pause_score=60.0,
            )
        ]

    monkeypatch.setattr(cli, "get_clip_provider", lambda: FakeClipProvider())
    monkeypatch.setattr(cli, "transcribe_video", _fake_transcribe)
    monkeypatch.setattr(cli, "select_clips", _fake_select)

    code = cli.main(["run", str(sample), "--count", "3", "--style", "boxed"])
    out = capsys.readouterr().out

    assert code == 0
    assert "5/5 Finished!" in out
    assert "Clip potential: 83.0/100" in out

    created = list(videos_dir.iterdir())
    assert len(created) == 1
    clip_dir = created[0] / "clips" / "clip_01"
    assert (created[0] / "clips.json").exists()
    assert (clip_dir / "clip.mp4").exists()
    assert (clip_dir / "captions.ass").exists()
    assert (clip_dir / "captions.srt").exists()
    assert (clip_dir / "thumbnail.jpg").exists()
    assert len(list((clip_dir / "frames").glob("frame_*.jpg"))) == 3
    assert not (clip_dir / "raw.mp4").exists()


def test_cli_run_rejects_bad_count(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["run", "some.mp4", "--count", "1"])
    err = capsys.readouterr().err
    assert code == 1
    assert "between 2 and 10" in err


def test_cli_create_user_prompts_securely_and_checks_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    engine = create_db_engine(tmp_path / "app.db")
    try:
        init_db(engine)
        monkeypatch.setattr(cli, "get_engine", lambda: engine)

        answers = iter(["secret123", "different"])
        monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(answers))
        assert cli.main(["create-user", "alice"]) == 1
        assert "do not match" in capsys.readouterr().err

        answers_ok = iter(["secret123", "secret123"])
        monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(answers_ok))
        assert cli.main(["create-user", "Alice"]) == 0
        out = capsys.readouterr().out
        assert "Created user 'alice'" in out
        assert "secret123" not in out
    finally:
        engine.dispose()
