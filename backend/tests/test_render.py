from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.pipeline.captions import write_ass_captions
from app.pipeline.crop import FrameCrop
from app.pipeline.ingest import probe_media
from app.pipeline.render import (
    ASSETS_FONTS_DIR,
    RenderError,
    audio_encode_args,
    burn_in_captions,
    cut_clip,
    detect_video_encoder,
    render_blurred_vertical,
    render_debug_video,
    render_tracked_vertical,
    video_encode_args,
)
from app.pipeline.transcribe import Word


def _make_work_video(output: Path, duration: int = 7) -> Path:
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
            f"testsrc=duration={duration}:size=640x360:rate=30",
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


def test_cut_clip_extracts_exact_range_and_reencodes(tmp_path: Path) -> None:
    work = _make_work_video(tmp_path / "work.mp4", duration=7)
    out = tmp_path / "clip.mp4"

    result = cut_clip(work, 2.0, 5.0, out)

    assert result == out
    assert out.exists()
    assert not (tmp_path / "clip.tmp.mp4").exists()

    info = probe_media(out)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration == pytest.approx(3.0, abs=0.15)
    assert info.fps == pytest.approx(30.0, abs=0.5)


def test_cut_clip_rejects_bad_inputs_and_cleans_up(tmp_path: Path) -> None:
    with pytest.raises(RenderError) as exc_info:
        cut_clip(tmp_path / "missing.mp4", 0.0, 2.0, tmp_path / "out.mp4")
    assert exc_info.value.code == "video_missing"

    work = _make_work_video(tmp_path / "work.mp4", duration=2)
    with pytest.raises(RenderError) as exc_info:
        cut_clip(work, -1.0, 1.0, tmp_path / "out.mp4")
    assert exc_info.value.code == "invalid_range"

    with pytest.raises(RenderError) as exc_info:
        cut_clip(work, 2.0, 2.0, tmp_path / "out.mp4")
    assert exc_info.value.code == "invalid_range"

    bad = tmp_path / "bad.mp4"
    bad.write_text("not a video", encoding="utf-8")
    with pytest.raises(RenderError) as exc_info:
        cut_clip(bad, 0.0, 1.0, tmp_path / "bad_out.mp4")
    assert exc_info.value.code == "cut_failed"
    assert not (tmp_path / "bad_out.tmp.mp4").exists()


def test_render_blurred_vertical_outputs_1080x1920(tmp_path: Path) -> None:
    work = _make_work_video(tmp_path / "work.mp4", duration=4)
    out = tmp_path / "vertical.mp4"

    result = render_blurred_vertical(work, 1.0, 3.0, out)

    assert result == out
    assert out.exists()
    assert not (tmp_path / "vertical.tmp.mp4").exists()

    info = probe_media(out)
    assert info.width == 1080
    assert info.height == 1920
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration == pytest.approx(2.0, abs=0.15)
    assert info.fps == pytest.approx(30.0, abs=0.5)


def test_detect_video_encoder_and_encode_args() -> None:
    def _nvenc_ok(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert "h264_nvenc" in cmd
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    def _nvenc_fail(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd, returncode=-1, stdout="", stderr="Cannot load nvcuda.dll"
        )

    assert detect_video_encoder(runner=_nvenc_ok) == "h264_nvenc"
    assert detect_video_encoder(runner=_nvenc_fail) == "libx264"
    assert "h264_nvenc" in video_encode_args("h264_nvenc")
    assert "libx264" in video_encode_args("libx264")
    assert "aac" in audio_encode_args()


def test_render_tracked_vertical_pipes_crop_and_blur_with_audio(tmp_path: Path) -> None:
    work = _make_work_video(tmp_path / "work.mp4", duration=3)
    out = tmp_path / "tracked.mp4"

    crops = [
        FrameCrop(frame_idx=i, layout="crop", x=100, y=0, w=202, h=360)
        for i in range(30)
    ] + [
        FrameCrop(frame_idx=i, layout="blur", x=0, y=0, w=640, h=360)
        for i in range(30, 60)
    ]

    result = render_tracked_vertical(work, 0.5, 2.5, out, crop_path=crops)
    assert result == out
    assert out.exists()
    assert not (tmp_path / "tracked.tmp.mp4").exists()

    info = probe_media(out)
    assert info.width == 1080
    assert info.height == 1920
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration == pytest.approx(2.0, abs=0.15)
    assert info.fps == pytest.approx(30.0, abs=0.5)


def test_render_debug_video_outputs_overlay_video_and_stats(tmp_path: Path) -> None:
    work = _make_work_video(tmp_path / "work.mp4", duration=2)
    out = tmp_path / "debug.mp4"

    stats = render_debug_video(work, 0.0, 1.5, out)

    assert stats.output_path == out
    assert out.exists()
    assert not (tmp_path / "debug.tmp.mp4").exists()
    assert stats.checked_frames > 0
    info = probe_media(out)
    assert info.width == 640
    assert info.height == 360
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"


def test_render_tracked_vertical_manual_and_full_overrides(tmp_path: Path) -> None:
    work = _make_work_video(tmp_path / "work.mp4", duration=2)

    manual = render_tracked_vertical(
        work, 0.0, 1.0, tmp_path / "manual.mp4", crop_mode="manual", crop_x=0.0
    )
    info_m = probe_media(manual)
    assert (info_m.width, info_m.height) == (1080, 1920)
    assert info_m.video_codec == "h264" and info_m.audio_codec == "aac"

    full = render_tracked_vertical(
        work, 0.0, 1.0, tmp_path / "full.mp4", crop_mode="full"
    )
    info_f = probe_media(full)
    assert (info_f.width, info_f.height) == (1080, 1920)
    assert info_f.video_codec == "h264" and info_f.audio_codec == "aac"


def test_burn_in_captions_runs_in_clip_dir_and_renders_video(tmp_path: Path) -> None:
    clip_dir = tmp_path / "clip"
    clip_dir.mkdir()
    work = _make_work_video(tmp_path / "work.mp4", duration=2)
    raw = render_blurred_vertical(work, 0.0, 1.5, clip_dir / "raw.mp4")

    words = [
        Word(i=0, start=0.1, end=0.6, text="Watch", probability=0.95),
        Word(i=1, start=0.6, end=1.2, text="this!", probability=0.95),
    ]
    ass_path = write_ass_captions(
        words,
        0.0,
        1.5,
        clip_dir / "captions.ass",
        style="bold_pop",
        headline="Two line test headline right here",
    )
    out = clip_dir / "captioned.mp4"

    result = burn_in_captions(raw, ass_path, out, fonts_dir=ASSETS_FONTS_DIR)
    assert result == out
    assert out.exists()
    assert not (clip_dir / "captioned.tmp.mp4").exists()

    info = probe_media(out)
    assert (info.width, info.height) == (1080, 1920)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration == pytest.approx(1.5, abs=0.15)


def test_burn_in_captions_validates_inputs(tmp_path: Path) -> None:
    existing = tmp_path / "exists.txt"
    existing.write_text("x", encoding="utf-8")

    with pytest.raises(RenderError) as exc_info:
        burn_in_captions(tmp_path / "no.mp4", existing, tmp_path / "out.mp4")
    assert exc_info.value.code == "video_missing"

    with pytest.raises(RenderError) as exc_info:
        burn_in_captions(existing, tmp_path / "no.ass", tmp_path / "out.mp4")
    assert exc_info.value.code == "captions_missing"

    with pytest.raises(RenderError) as exc_info:
        burn_in_captions(
            existing,
            existing,
            tmp_path / "out.mp4",
            fonts_dir=tmp_path / "no_fonts",
        )
    assert exc_info.value.code == "fonts_missing"
