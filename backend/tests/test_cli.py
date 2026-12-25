from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app import cli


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
