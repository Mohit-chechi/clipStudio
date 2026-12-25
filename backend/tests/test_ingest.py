from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from app.pipeline.ingest import (
    MAX_DURATION_SECONDS,
    MAX_FILE_BYTES,
    IngestError,
    MediaInfo,
    create_video_dir,
    generate_video_id,
    get_video_dir,
    ingest_local_file,
    validate_media_info,
    validate_video_id,
)


def _make_test_video(
    output: Path,
    *,
    with_video: bool = True,
    with_audio: bool = True,
    duration: int = 2,
) -> Path:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if with_video:
        cmd += ["-f", "lavfi", "-i", f"testsrc=duration={duration}:size=320x180:rate=30"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
    if with_video:
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if with_audio:
        cmd += ["-c:a", "aac"]
    cmd.append(str(output))
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, shell=False)
    assert res.returncode == 0, f"ffmpeg failed: {res.stderr}"
    return output


def test_generate_video_id_is_random_hex() -> None:
    ids = [generate_video_id() for _ in range(100)]
    assert len(set(ids)) == 100
    for vid in ids:
        assert re.fullmatch(r"[0-9a-f]{32}", vid)


def test_create_video_dir_creates_folder_under_base(tmp_path: Path) -> None:
    vid, folder = create_video_dir(base_dir=tmp_path)

    assert folder.exists()
    assert folder.is_dir()
    assert folder.name == vid
    assert folder.parent == tmp_path.resolve()
    assert get_video_dir(vid, base_dir=tmp_path) == folder


def test_create_video_dir_refuses_existing_folder(tmp_path: Path) -> None:
    vid, _ = create_video_dir(base_dir=tmp_path)
    with pytest.raises(FileExistsError):
        create_video_dir(video_id=vid, base_dir=tmp_path)


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "../secret",
        "..\\secret",
        "my-video.mp4",
        "a/b",
        "a\\b",
        "CON",
        "0" * 31,
        "0" * 33,
        "A" * 32,
        "g" * 32,
    ],
)
def test_validate_and_get_video_dir_reject_bad_ids(
    tmp_path: Path, bad_id: str
) -> None:
    with pytest.raises(IngestError) as exc_info:
        validate_video_id(bad_id)
    assert exc_info.value.code == "invalid_video_id"

    with pytest.raises(IngestError):
        get_video_dir(bad_id, base_dir=tmp_path)


def test_ingest_local_file_valid_video(tmp_path: Path) -> None:
    src = _make_test_video(tmp_path / "My Weird Name!.mp4", duration=2)
    videos_root = tmp_path / "videos"

    vid, folder, info = ingest_local_file(src, base_dir=videos_root)

    assert re.fullmatch(r"[0-9a-f]{32}", vid)
    assert folder.parent == videos_root.resolve()
    assert info.source_path == folder / "source.mp4"
    assert info.source_path.exists()
    assert "Weird" not in info.source_path.name
    assert info.has_video is True
    assert info.has_audio is True
    assert info.width == 320
    assert info.height == 180
    assert 1.5 <= info.duration <= 2.5


def test_ingest_local_file_no_audio_shows_plain_message_and_cleans_up(
    tmp_path: Path,
) -> None:
    src = _make_test_video(tmp_path / "silent.mp4", with_audio=False, duration=2)
    videos_root = tmp_path / "videos"

    with pytest.raises(IngestError) as exc_info:
        ingest_local_file(src, base_dir=videos_root)

    assert exc_info.value.code == "no_audio"
    assert exc_info.value.message == "This file has no sound."
    assert list(videos_root.iterdir()) == []


def test_ingest_local_file_no_video_rejected(tmp_path: Path) -> None:
    src = _make_test_video(tmp_path / "audio_only.m4a", with_video=False, duration=2)
    videos_root = tmp_path / "videos"

    with pytest.raises(IngestError) as exc_info:
        ingest_local_file(src, base_dir=videos_root)

    assert exc_info.value.code == "no_video"
    assert list(videos_root.iterdir()) == []


def test_ingest_local_file_missing_and_invalid_rejected(tmp_path: Path) -> None:
    videos_root = tmp_path / "videos"
    with pytest.raises(IngestError) as exc_info:
        ingest_local_file(tmp_path / "missing.mp4", base_dir=videos_root)
    assert exc_info.value.code == "file_not_found"

    fake = tmp_path / "not_a_video.mp4"
    fake.write_text("hello world", encoding="utf-8")
    with pytest.raises(IngestError) as exc_info:
        ingest_local_file(fake, base_dir=videos_root)
    assert exc_info.value.code == "invalid_video"
    assert list(videos_root.iterdir()) == []


def test_validate_media_info_limits(tmp_path: Path) -> None:
    base = MediaInfo(
        duration=120.0,
        width=1920,
        height=1080,
        size_bytes=1024,
        has_video=True,
        has_audio=True,
        video_codec="h264",
        audio_codec="aac",
        source_path=tmp_path / "source.mp4",
    )
    validate_media_info(base)

    # Exact limits allowed
    validate_media_info(
        MediaInfo(**{**base.__dict__, "duration": float(MAX_DURATION_SECONDS)})
    )
    validate_media_info(MediaInfo(**{**base.__dict__, "size_bytes": MAX_FILE_BYTES}))

    # Over duration limit rejected with exact guide wording
    with pytest.raises(IngestError) as exc_info:
        validate_media_info(
            MediaInfo(**{**base.__dict__, "duration": float(MAX_DURATION_SECONDS) + 1})
        )
    assert exc_info.value.message == "The video is longer than 2 hours."

    # Over size limit rejected
    with pytest.raises(IngestError) as exc_info:
        validate_media_info(
            MediaInfo(**{**base.__dict__, "size_bytes": MAX_FILE_BYTES + 1})
        )
    assert exc_info.value.code == "file_too_large"
