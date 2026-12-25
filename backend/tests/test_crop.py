from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.pipeline.crop import (
    YUNET_MODEL_PATH,
    CropError,
    FaceBox,
    FaceSample,
    Shot,
    choose_shot_layouts,
    detect_faces_in_video,
    detect_shots,
    load_yunet_detector,
    pick_main_face,
    validate_yunet_model,
)


def test_validate_yunet_model_rejects_missing_and_lfs_pointer(tmp_path: Path) -> None:
    with pytest.raises(CropError) as exc_info:
        validate_yunet_model(tmp_path / "missing.onnx")
    assert exc_info.value.code == "face_model_missing"

    pointer = tmp_path / "pointer.onnx"
    pointer.write_text(
        "version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 232589\n",
        encoding="utf-8",
    )
    with pytest.raises(CropError) as exc_info:
        validate_yunet_model(pointer)
    assert exc_info.value.code == "face_model_invalid"


def test_real_yunet_model_loads_in_opencv() -> None:
    path = validate_yunet_model(YUNET_MODEL_PATH)
    assert path.stat().st_size > 200_000
    detector = load_yunet_detector((320, 320))
    assert detector is not None


def test_detect_shots_finds_hard_cut_and_single_shot(tmp_path: Path) -> None:
    # 2s blue + 2s red -> hard scene cut at frame 60 (2.0s)
    cut_video = tmp_path / "hard_cut.mp4"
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
            "color=c=blue:s=320x180:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=320x180:d=2:r=30",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(cut_video),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, res.stderr

    shots = detect_shots(cut_video)
    assert len(shots) == 2
    assert shots[0].start_frame == 0
    assert 58 <= shots[0].end_frame <= 62
    assert shots[1].start_frame == shots[0].end_frame

    # Single constant-color video -> 1 shot
    single = tmp_path / "single.mp4"
    res2 = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=320x180:d=2:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(single),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res2.returncode == 0, res2.stderr

    one_shot = detect_shots(single)
    assert len(one_shot) == 1
    assert one_shot[0].start_frame == 0


def test_pick_main_face_requires_2x_area_over_second() -> None:
    assert pick_main_face([]) is None

    solo = FaceBox(x=10, y=10, w=100, h=100, score=0.95)
    assert pick_main_face([solo]) == solo

    # 100x100 (10000) vs 70x70 (4900): 10000 >= 2 * 4900 (9800) -> main face!
    small = FaceBox(x=200, y=10, w=70, h=70, score=0.9)
    assert pick_main_face([small, solo]) == solo

    # Two similar-sized faces -> no main face (blurred full-frame later)
    peer = FaceBox(x=200, y=10, w=80, h=80, score=0.92)  # area 6400 -> 10000 < 12800
    assert pick_main_face([solo, peer]) is None


def test_detect_faces_in_video_samples_every_6th_frame(tmp_path: Path) -> None:
    vid = tmp_path / "blank.mp4"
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
            "color=c=black:s=320x180:d=1:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(vid),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, res.stderr

    samples, w, h = detect_faces_in_video(vid)
    assert (w, h) == (320, 180)
    # 30 frames sampled every 6th -> frames 0, 6, 12, 18, 24 (5 samples)
    assert [s.frame_idx for s in samples] == [0, 6, 12, 18, 24]
    assert all(s.main_face is None for s in samples)


def test_choose_shot_layouts_applies_70_percent_rule() -> None:
    face = FaceBox(x=10, y=10, w=50, h=50, score=0.9)
    shots = [
        Shot(start_frame=0, end_frame=60, start_time=0.0, end_time=2.0),    # 7/10 -> crop
        Shot(start_frame=60, end_frame=120, start_time=2.0, end_time=4.0),  # 6/10 -> blur
        Shot(start_frame=120, end_frame=150, start_time=4.0, end_time=5.0), # 0 samples -> blur
    ]
    samples = [
        FaceSample(
            frame_idx=i * 6,
            faces=(face,) if i < 7 else (),
            main_face=face if i < 7 else None,
        )
        for i in range(10)
    ] + [
        FaceSample(
            frame_idx=60 + i * 6,
            faces=(face,) if i < 6 else (),
            main_face=face if i < 6 else None,
        )
        for i in range(10)
    ]

    plans = choose_shot_layouts(shots, samples)
    assert [p.layout for p in plans] == ["crop", "blur", "blur"]
    assert plans[0].face_ratio == pytest.approx(0.7)
    assert plans[1].face_ratio == pytest.approx(0.6)
    assert plans[2].face_ratio == 0.0
