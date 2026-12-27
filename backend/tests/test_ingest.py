from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Self

import pytest

from app.pipeline.ingest import (
    MAX_DURATION_SECONDS,
    MAX_FILE_BYTES,
    YOUTUBE_FORMAT,
    IngestError,
    MediaInfo,
    create_video_dir,
    download_youtube_video,
    fetch_youtube_info,
    generate_video_id,
    get_video_dir,
    ingest_local_file,
    make_preview_copy,
    make_working_copy,
    validate_media_info,
    validate_video_id,
    validate_youtube_url,
)


def _make_test_video(
    output: Path,
    *,
    with_video: bool = True,
    with_audio: bool = True,
    duration: int = 2,
    size: str = "320x180",
    rate: int = 30,
) -> Path:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if with_video:
        cmd += ["-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={rate}"]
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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "  https://youtube.com/watch?v=abcDEF_1234&list=PL123&t=42  ",
            "https://www.youtube.com/watch?v=abcDEF_1234",
        ),
        (
            "https://m.youtube.com/watch?v=-_123456789",
            "https://www.youtube.com/watch?v=-_123456789",
        ),
        (
            "https://youtu.be/dQw4w9WgXcQ?si=tracking123",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
        (
            "https://www.youtube.com/live/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        ),
    ],
)
def test_validate_youtube_url_accepts_allowed_https_links(
    raw: str, expected: str
) -> None:
    assert validate_youtube_url(raw, allow_youtube_links=True) == expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not a url",
        "http://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
        "file:///C:/videos/test.mp4",
        "javascript:alert(1)",
        "//www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com@evil.com/watch?v=dQw4w9WgXcQ",
        "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/",
        "https://www.youtube.com/playlist?list=PL123456",
        "https://www.youtube.com/@somechannel",
        "https://www.youtube.com/watch?v=short",
        "https://youtu.be/",
        "https://youtu.be/dQw4w9WgXcQ/extra",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ extra",
    ],
)
def test_validate_youtube_url_rejects_bad_links(bad_url: str) -> None:
    with pytest.raises(IngestError) as exc_info:
        validate_youtube_url(bad_url, allow_youtube_links=True)
    assert exc_info.value.code == "invalid_youtube_url"


def test_validate_youtube_url_disabled_blocks_even_valid_link() -> None:
    with pytest.raises(IngestError) as exc_info:
        validate_youtube_url(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            allow_youtube_links=False,
        )
    assert exc_info.value.code == "youtube_links_disabled"


def _fake_runner(
    *, returncode: int = 0, stdout: str = "", stderr: str = ""
) -> Any:
    def _run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert "--dump-single-json" in cmd
        assert "--no-playlist" in cmd
        assert "--cookies" not in cmd
        assert "--proxy" not in cmd
        return subprocess.CompletedProcess(
            args=cmd, returncode=returncode, stdout=stdout, stderr=stderr
        )

    return _run


def test_fetch_youtube_info_parses_metadata() -> None:
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Me at the zoo",
            "duration": 19,
            "is_live": False,
            "live_status": "not_live",
            "channel": "jawed",
        }
    )
    info = fetch_youtube_info(
        "https://youtu.be/jNQXAC9IVRw",
        allow_youtube_links=True,
        runner=_fake_runner(stdout=payload),
    )
    assert info.video_id == "jNQXAC9IVRw"
    assert info.title == "Me at the zoo"
    assert info.duration == 19.0
    assert info.is_live is False
    assert info.live_status == "not_live"
    assert info.channel == "jawed"


@pytest.mark.parametrize(
    ("is_live", "live_status"),
    [(True, "is_live"), (False, "is_live"), (False, "is_upcoming")],
)
def test_fetch_youtube_info_refuses_live_and_upcoming(
    is_live: bool, live_status: str
) -> None:
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Live stream",
            "duration": 0,
            "is_live": is_live,
            "live_status": live_status,
        }
    )
    with pytest.raises(IngestError) as exc_info:
        fetch_youtube_info(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            allow_youtube_links=True,
            runner=_fake_runner(stdout=payload),
        )
    assert exc_info.value.code == "live_video"
    assert exc_info.value.message == "Live videos are not supported yet."


def test_fetch_youtube_info_refuses_too_long() -> None:
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Long talk",
            "duration": MAX_DURATION_SECONDS + 1,
            "is_live": False,
            "live_status": "not_live",
        }
    )
    with pytest.raises(IngestError) as exc_info:
        fetch_youtube_info(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            allow_youtube_links=True,
            runner=_fake_runner(stdout=payload),
        )
    assert exc_info.value.code == "video_too_long"
    assert exc_info.value.message == "The video is longer than 2 hours."


@pytest.mark.parametrize(
    ("stderr", "expected_code", "expected_msg"),
    [
        (
            "ERROR: Private video. Sign in if you've been granted access",
            "video_unavailable",
            "This video is private or unavailable.",
        ),
        (
            "ERROR: Sign in to confirm your age. This video may be inappropriate for some users.",
            "age_restricted",
            "Age-restricted videos cannot be downloaded. Upload the file instead.",
        ),
        (
            "ERROR: This live event will begin in 3 hours.",
            "live_video",
            "Live videos are not supported yet.",
        ),
    ],
)
def test_fetch_youtube_info_maps_ytdlp_errors(
    stderr: str, expected_code: str, expected_msg: str
) -> None:
    with pytest.raises(IngestError) as exc_info:
        fetch_youtube_info(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            allow_youtube_links=True,
            runner=_fake_runner(returncode=1, stderr=stderr),
        )
    assert exc_info.value.code == expected_code
    assert exc_info.value.message == expected_msg


def test_fetch_youtube_info_disabled_never_calls_ytdlp() -> None:
    def _should_not_run(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("yt-dlp must not run when ALLOW_YOUTUBE_LINKS=false")

    with pytest.raises(IngestError) as exc_info:
        fetch_youtube_info(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            allow_youtube_links=False,
            runner=_should_not_run,
        )
    assert exc_info.value.code == "youtube_links_disabled"


class _FakePopen:
    def __init__(self, lines: list[str], returncode: int, on_start: Any = None) -> None:
        self.stdout = iter(lines)
        self._returncode = returncode
        self._on_start = on_start

    def __enter__(self) -> Self:
        if self._on_start is not None:
            self._on_start()
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def wait(self) -> int:
        return self._returncode


def test_youtube_format_prefers_direct_mp4_with_fallback() -> None:
    assert YOUTUBE_FORMAT == (
        "bv*[height<=1080][ext=mp4][vcodec^=avc1][protocol^=http]+ba[ext=m4a][protocol^=http]/"
        "bv*[height<=1080][ext=mp4][protocol^=http]+ba[ext=m4a][protocol^=http]/"
        "bv*[height<=1080]+ba/b[height<=1080]"
    )


def test_download_youtube_video_reports_progress_and_validates(tmp_path: Path) -> None:
    sample = _make_test_video(tmp_path / "sample.mp4", duration=2)
    videos_root = tmp_path / "videos"
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Sample YT Video",
            "duration": 2,
            "is_live": False,
            "live_status": "not_live",
        }
    )
    seen_progress: list[float] = []

    def _fake_popen(cmd: list[str], **kwargs: Any) -> _FakePopen:
        assert kwargs.get("shell") is False
        assert "--no-playlist" in cmd
        assert "--format" in cmd and YOUTUBE_FORMAT in cmd
        assert "--merge-output-format" in cmd and "mp4" in cmd
        assert "--cookies" not in cmd
        assert "--proxy" not in cmd
        out_idx = cmd.index("--output") + 1
        out_path = Path(cmd[out_idx].replace("%(ext)s", "mp4"))

        def _write_file() -> None:
            out_path.write_bytes(sample.read_bytes())

        return _FakePopen(
            lines=[" 12.5%\n", " 55.0%\n", "100.0%\n"],
            returncode=0,
            on_start=_write_file,
        )

    vid, folder, yt_info, media_info = download_youtube_video(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        base_dir=videos_root,
        allow_youtube_links=True,
        on_progress=seen_progress.append,
        info_runner=_fake_runner(stdout=payload),
        popen_factory=_fake_popen,
    )

    assert re.fullmatch(r"[0-9a-f]{32}", vid)
    assert folder.exists()
    assert yt_info.title == "Sample YT Video"
    assert media_info.source_path == folder / "source.mp4"
    assert seen_progress == [12.5, 55.0, 100.0]


def test_download_youtube_video_failure_cleans_up_folder(tmp_path: Path) -> None:
    videos_root = tmp_path / "videos"
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Huge video",
            "duration": 60,
            "is_live": False,
            "live_status": "not_live",
        }
    )

    def _fail_popen(cmd: list[str], **kwargs: Any) -> _FakePopen:
        return _FakePopen(
            lines=["ERROR: File is larger than max-filesize (4294967296 bytes)\n"],
            returncode=1,
        )

    with pytest.raises(IngestError) as exc_info:
        download_youtube_video(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            base_dir=videos_root,
            allow_youtube_links=True,
            info_runner=_fake_runner(stdout=payload),
            popen_factory=_fail_popen,
        )

    assert exc_info.value.code == "file_too_large"
    assert exc_info.value.message == "This file is larger than 4 GB."
    assert list(videos_root.iterdir()) == []


def test_download_youtube_video_retries_on_403_with_fallback_format(tmp_path: Path) -> None:
    sample = _make_test_video(tmp_path / "sample.mp4", duration=2)
    videos_root = tmp_path / "videos"
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Retry YT Video",
            "duration": 2,
            "is_live": False,
            "live_status": "not_live",
        }
    )
    seen_formats: list[str] = []

    def _flaky_popen(cmd: list[str], **kwargs: Any) -> _FakePopen:
        fmt = cmd[cmd.index("--format") + 1]
        seen_formats.append(fmt)
        out_idx = cmd.index("--output") + 1
        out_path = Path(cmd[out_idx].replace("%(ext)s", "mp4"))
        if len(seen_formats) == 1:
            return _FakePopen(
                lines=[
                    " 100.0%\n",
                    "ERROR: unable to download video data: HTTP Error 403: Forbidden\n",
                ],
                returncode=1,
            )

        def _write_file() -> None:
            out_path.write_bytes(sample.read_bytes())

        return _FakePopen(lines=[" 100.0%\n"], returncode=0, on_start=_write_file)

    _vid, folder, yt_info, media_info = download_youtube_video(
        "https://www.youtube.com/watch?v=jNQXAC9IVRw",
        base_dir=videos_root,
        allow_youtube_links=True,
        info_runner=_fake_runner(stdout=payload),
        popen_factory=_flaky_popen,
    )

    assert len(seen_formats) == 2
    assert seen_formats[0] == YOUTUBE_FORMAT
    assert seen_formats[1] != YOUTUBE_FORMAT
    assert yt_info.title == "Retry YT Video"
    assert media_info.source_path == folder / "source.mp4"


def test_download_youtube_video_maps_persistent_403_error(tmp_path: Path) -> None:
    videos_root = tmp_path / "videos"
    payload = json.dumps(
        {
            "id": "jNQXAC9IVRw",
            "title": "Blocked YT Video",
            "duration": 60,
            "is_live": False,
            "live_status": "not_live",
        }
    )
    calls = 0

    def _always_403(cmd: list[str], **kwargs: Any) -> _FakePopen:
        nonlocal calls
        calls += 1
        return _FakePopen(
            lines=["ERROR: unable to download video data: HTTP Error 403: Forbidden\n"],
            returncode=1,
        )

    with pytest.raises(IngestError) as exc_info:
        download_youtube_video(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            base_dir=videos_root,
            allow_youtube_links=True,
            info_runner=_fake_runner(stdout=payload),
            popen_factory=_always_403,
        )

    assert calls == 3
    assert exc_info.value.code == "youtube_forbidden"
    assert "blocked this download" in exc_info.value.message.lower()
    assert list(videos_root.iterdir()) == []


def test_make_working_copy_landscape_24fps_to_30fps_cfr(tmp_path: Path) -> None:
    src = _make_test_video(
        tmp_path / "source_24.mp4", duration=1, size="1280x720", rate=24
    )
    video_dir = tmp_path / "out"
    video_dir.mkdir()

    info = make_working_copy(src, video_dir)

    assert info.source_path == video_dir / "work.mp4"
    assert info.source_path.exists()
    assert not (video_dir / "work.tmp.mp4").exists()
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.width == 1280
    assert info.height == 720
    assert info.fps == pytest.approx(30.0, abs=0.5)


def test_make_working_copy_caps_oversized_landscape_and_portrait(
    tmp_path: Path,
) -> None:
    land_src = _make_test_video(
        tmp_path / "big_land.mp4", duration=1, size="2200x1238", rate=25
    )
    land_dir = tmp_path / "land"
    land_dir.mkdir()
    land = make_working_copy(land_src, land_dir)
    assert land.width <= 1920 and land.height <= 1080
    assert land.width % 2 == 0 and land.height % 2 == 0
    assert land.width > land.height
    assert land.fps == pytest.approx(30.0, abs=0.5)

    port_src = _make_test_video(
        tmp_path / "big_port.mp4", duration=1, size="1200x2134", rate=25
    )
    port_dir = tmp_path / "port"
    port_dir.mkdir()
    port = make_working_copy(port_src, port_dir)
    assert port.width <= 1080 and port.height <= 1920
    assert port.width % 2 == 0 and port.height % 2 == 0
    assert port.height > port.width
    assert port.fps == pytest.approx(30.0, abs=0.5)


def test_make_working_copy_failure_cleans_temp_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.mp4"
    bad.write_text("not a video", encoding="utf-8")
    video_dir = tmp_path / "out"
    video_dir.mkdir()

    with pytest.raises(IngestError) as exc_info:
        make_working_copy(bad, video_dir)

    assert exc_info.value.code == "transcode_failed"
    assert not (video_dir / "work.tmp.mp4").exists()
    assert not (video_dir / "work.mp4").exists()


def test_make_preview_copy_caps_720p_and_uses_faststart(tmp_path: Path) -> None:
    land_work = _make_test_video(
        tmp_path / "land_work.mp4", duration=1, size="1920x1080", rate=30
    )
    land_dir = tmp_path / "land_out"
    land_dir.mkdir()
    preview = make_preview_copy(land_work, land_dir)

    assert preview.source_path == land_dir / "preview.mp4"
    assert not (land_dir / "preview.tmp.mp4").exists()
    assert preview.video_codec == "h264"
    assert preview.audio_codec == "aac"
    assert preview.width == 1280
    assert preview.height == 720

    # Faststart puts the `moov` box before `mdat` so browsers can seek immediately.
    raw = preview.source_path.read_bytes()
    assert raw.find(b"moov") != -1
    assert raw.find(b"mdat") != -1
    assert raw.find(b"moov") < raw.find(b"mdat")

    # Upright portrait stays portrait capped at 720x1280.
    port_work = _make_test_video(
        tmp_path / "port_work.mp4", duration=1, size="1080x1920", rate=30
    )
    port_dir = tmp_path / "port_out"
    port_dir.mkdir()
    port_preview = make_preview_copy(port_work, port_dir)
    assert port_preview.width == 720
    assert port_preview.height == 1280
