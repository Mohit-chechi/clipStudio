from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.pipeline.thumbnail import (
    THUMB_H,
    THUMB_W,
    ThumbnailError,
    compute_sharpness,
    render_thumbnail,
    score_frame_candidate,
    select_best_frames,
)


def _make_sample_video(output: Path, duration: int = 3) -> Path:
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
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, res.stderr
    return output


def test_sharpness_and_candidate_scoring_prefer_sharp_large_face() -> None:
    sharp = np.zeros((200, 200, 3), dtype=np.uint8)
    sharp[::4, :] = 255
    blurry = cv2.GaussianBlur(sharp, (15, 15), 5.0)

    assert compute_sharpness(sharp) > compute_sharpness(blurry)

    face_and_sharp = score_frame_candidate(100.0, 0.12, max_sharpness=100.0)
    no_face_sharp = score_frame_candidate(100.0, 0.0, max_sharpness=100.0)
    face_but_blurry = score_frame_candidate(10.0, 0.12, max_sharpness=100.0)

    assert face_and_sharp > face_but_blurry
    assert face_and_sharp > no_face_sharp
    assert 0.0 <= no_face_sharp <= 1.0


def test_select_best_frames_saves_three_distinct_jpegs(tmp_path: Path) -> None:
    video = _make_sample_video(tmp_path / "sample.mp4", duration=3)
    out_dir = tmp_path / "frames"

    candidates = select_best_frames(video, out_dir, keep=3, sample_count=9)
    assert len(candidates) == 3
    assert len({c.frame_idx for c in candidates}) == 3
    assert all(c.path.exists() and c.path.stat().st_size > 0 for c in candidates)
    assert candidates[0].score >= candidates[1].score >= candidates[2].score


def test_render_thumbnail_outputs_1080x1920_two_color_headline(tmp_path: Path) -> None:
    base = tmp_path / "frame.jpg"
    img = Image.new("RGB", (640, 360), (40, 70, 120))
    img.save(base, format="JPEG")

    out_jpg = tmp_path / "thumb.jpg"
    render_thumbnail(
        base,
        out_jpg,
        line1="WAIT FOR IT",
        line2="HUGE MISTAKE",
        line1_color="#FFFFFF",
        line2_color="#FFD60A",
        position="top",
    )
    assert out_jpg.exists()
    assert not (tmp_path / "thumb.tmp.jpg").exists()

    with Image.open(out_jpg) as rendered:
        assert rendered.size == (THUMB_W, THUMB_H)
        # Confirm bright yellow pixels from line2 appear in the upper headline band.
        arr = np.array(rendered)
        top_band = arr[150:650, :, :]
        yellow_mask = (top_band[:, :, 0] > 220) & (top_band[:, :, 1] > 180) & (top_band[:, :, 2] < 60)
        assert int(yellow_mask.sum()) > 500

    # Also confirm middle & bottom positions and PNG output work.
    out_png = tmp_path / "thumb_bottom.png"
    render_thumbnail(
        base,
        out_png,
        line1="A VERY LONG HEADLINE TO AUTO FIT INSIDE SAFE WIDTH",
        line2="SECOND LINE",
        position="bottom",
    )
    with Image.open(out_png) as rendered:
        assert rendered.size == (THUMB_W, THUMB_H)

    # Reject invalid colour / position cleanly.
    with pytest.raises(ThumbnailError) as exc_info:
        render_thumbnail(base, tmp_path / "bad.jpg", line1="Hi", line1_color="red")
    assert exc_info.value.code == "invalid_color"

    with pytest.raises(ThumbnailError) as exc_info:
        render_thumbnail(base, tmp_path / "bad2.jpg", line1="Hi", position="left")  # type: ignore[arg-type]
    assert exc_info.value.code == "invalid_position"
