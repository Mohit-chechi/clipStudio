from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from app.pipeline.transcribe import TranscribeError, extract_audio


def _make_work_mp4(output: Path) -> Path:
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
            "testsrc=duration=2:size=320x180:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, f"ffmpeg failed: {res.stderr}"
    return output


def test_extract_audio_produces_mono_16khz_wav(tmp_path: Path) -> None:
    work = _make_work_mp4(tmp_path / "work.mp4")

    wav = extract_audio(work, tmp_path)

    assert wav == tmp_path / "audio.wav"
    assert wav.exists()
    assert not (tmp_path / "audio.tmp.wav").exists()

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            str(wav),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert probe.returncode == 0
    streams = json.loads(probe.stdout)["streams"]
    assert len(streams) == 1
    audio = streams[0]
    assert audio["codec_type"] == "audio"
    assert audio["codec_name"] == "pcm_s16le"
    assert audio["channels"] == 1
    assert audio["sample_rate"] == "16000"


def test_extract_audio_missing_and_invalid_cleanup(tmp_path: Path) -> None:
    with pytest.raises(TranscribeError) as exc_info:
        extract_audio(tmp_path / "missing.mp4", tmp_path)
    assert exc_info.value.code == "video_missing"

    bad = tmp_path / "bad.mp4"
    bad.write_text("not a video", encoding="utf-8")
    with pytest.raises(TranscribeError) as exc_info:
        extract_audio(bad, tmp_path)
    assert exc_info.value.code == "audio_extract_failed"
    assert not (tmp_path / "audio.tmp.wav").exists()
    assert not (tmp_path / "audio.wav").exists()
