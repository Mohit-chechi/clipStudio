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
    ShotPlan,
    choose_shot_layouts,
    compute_vertical_crop_size,
    detect_faces_in_video,
    detect_shots,
    load_yunet_detector,
    pick_main_face,
    plan_crop_override,
    smooth_crop_path,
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


def test_smooth_crop_path_deadband_speed_cap_and_cut_jump() -> None:
    crop_w, crop_h = compute_vertical_crop_size(1920, 1080)
    assert (crop_w, crop_h) == (608, 1080)

    def _face_at(cx: float) -> FaceBox:
        return FaceBox(x=cx - 50, y=200, w=100, h=100, score=0.95)

    # Shot 0: small jitter (<5% of 608 = 30.4px) is ignored, then big move is speed-capped
    s0 = Shot(start_frame=0, end_frame=40, start_time=0.0, end_time=1.333)
    samples0 = (
        FaceSample(0, (_face_at(600),), _face_at(600)),
        FaceSample(6, (_face_at(620),), _face_at(620)),   # +20px (<30.4px deadband) -> ignored
        FaceSample(12, (_face_at(1400),), _face_at(1400)), # +800px -> speed capped at 15%/s
    )
    # Shot 1: scene cut on far left -> MUST jump immediately at frame 40
    s1 = Shot(start_frame=40, end_frame=45, start_time=1.333, end_time=1.5)
    samples1 = (FaceSample(40, (_face_at(200),), _face_at(200)),)

    path = smooth_crop_path(
        [
            ShotPlan(shot=s0, layout="crop", face_ratio=1.0, samples=samples0),
            ShotPlan(shot=s1, layout="crop", face_ratio=1.0, samples=samples1),
        ],
        frame_w=1920,
        frame_h=1080,
        fps=30.0,
    )

    assert len(path) == 45
    # Initial position centered around x=600 -> left edge ~296
    assert path[0].x == 296
    # Small move (<5% crop width) produces zero drift
    assert path[6].x == 296

    # During large pan (frames 12..39), every step is <= 15% of 608 / 30 = 3.04 px/frame
    max_allowed_per_frame = 0.15 * crop_w / 30.0
    for i in range(1, 40):
        assert abs(path[i].x - path[i - 1].x) <= max_allowed_per_frame + 1.0

    # Scene cut at frame 40 jumps straight to left edge (clamped at 0)
    assert path[40].x == 0


def test_plan_crop_override_auto_manual_and_full() -> None:
    assert plan_crop_override("auto", 0, 10, 1920, 1080) is None

    left = plan_crop_override("manual", 0, 5, 1920, 1080, crop_x=-0.5)
    assert left is not None and len(left) == 5
    assert left[0].layout == "crop" and left[0].x == 0 and left[0].w == 608

    mid = plan_crop_override("manual", 0, 5, 1920, 1080, crop_x=0.5)
    assert mid is not None and mid[0].x == 656

    right = plan_crop_override("manual", 0, 5, 1920, 1080, crop_x=1.5)
    assert right is not None and right[0].x == 1312

    full = plan_crop_override("full", 0, 5, 1920, 1080)
    assert full is not None and all(f.layout == "blur" for f in full)

    with pytest.raises(CropError) as exc_info:
        plan_crop_override("weird", 0, 5, 1920, 1080)
    assert exc_info.value.code == "invalid_crop_mode"
