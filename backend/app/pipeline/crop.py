from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import cv2
from scenedetect import ContentDetector, detect

from app.config import PROJECT_ROOT

YUNET_MODEL_PATH = (
    PROJECT_ROOT / "backend" / "assets" / "face_detection_yunet_2023mar.onnx"
)
_MIN_MODEL_BYTES = 10_000
SAMPLE_EVERY_N_FRAMES = 6
FACE_SCORE_THRESHOLD = 0.7
MAIN_FACE_AREA_RATIO = 2.0
MIN_FACE_RATIO_FOR_CROP = 0.70
DEADBAND_RATIO = 0.05
SMOOTH_ALPHA = 0.20
MAX_SPEED_PER_SEC = 0.15
_MAX_DETECT_WIDTH = 640

CropMode = Literal["auto", "manual", "full", "dual"]


@dataclass(frozen=True)
class Shot:
    start_frame: int
    end_frame: int
    start_time: float
    end_time: float


@dataclass(frozen=True)
class FaceBox:
    x: float
    y: float
    w: float
    h: float
    score: float

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def center_x(self) -> float:
        return self.x + self.w / 2.0


@dataclass(frozen=True)
class FaceSample:
    frame_idx: int
    faces: tuple[FaceBox, ...]
    main_face: FaceBox | None


@dataclass(frozen=True)
class ShotPlan:
    shot: Shot
    layout: Literal["crop", "blur"]
    face_ratio: float
    samples: tuple[FaceSample, ...]


@dataclass(frozen=True)
class FrameCrop:
    frame_idx: int
    layout: Literal["crop", "blur"]
    x: int
    y: int
    w: int
    h: int


class CropError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_yunet_model(model_path: Path = YUNET_MODEL_PATH) -> Path:
    """Confirm the YuNet ONNX file exists and is the real model (not a Git LFS pointer)."""
    if not model_path.exists() or not model_path.is_file():
        raise CropError(
            "face_model_missing",
            "Face detection model file is missing from backend/assets/.",
        )
    header = model_path.read_bytes()[:40]
    if header.startswith(b"version https://git-lfs") or model_path.stat().st_size < _MIN_MODEL_BYTES:
        raise CropError(
            "face_model_invalid",
            "Face detection model looks like a tiny pointer file, not the real model.",
        )
    return model_path


def load_yunet_detector(
    input_size: tuple[int, int] = (320, 320),
    *,
    score_threshold: float = 0.7,
    model_path: Path = YUNET_MODEL_PATH,
) -> Any:
    """Load OpenCV's YuNet face detector from `model_path`."""
    valid_path = validate_yunet_model(model_path)
    return cv2.FaceDetectorYN.create(
        str(valid_path),
        "",
        input_size,
        score_threshold=score_threshold,
    )


def detect_shots(
    video_path: Path,
    *,
    threshold: float = 27.0,
    min_scene_len: int = 15,
    start_time: float | None = None,
    end_time: float | None = None,
) -> list[Shot]:
    """Find camera shot boundaries in `video_path` using PySceneDetect."""
    if not video_path.exists() or not video_path.is_file():
        raise CropError("video_missing", "Video file was not found.")

    detector = ContentDetector(threshold=threshold, min_scene_len=min_scene_len)
    scenes = detect(
        str(video_path),
        detector,
        start_time=start_time,
        end_time=end_time,
        start_in_scene=True,
    )
    shots = [
        Shot(
            start_frame=start_tc.frame_num,
            end_frame=end_tc.frame_num,
            start_time=round(start_tc.seconds, 3),
            end_time=round(end_tc.seconds, 3),
        )
        for start_tc, end_tc in scenes
        if end_tc.frame_num > start_tc.frame_num
    ]
    if shots:
        return shots

    cap = cv2.VideoCapture(str(video_path))
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    if total <= 0:
        raise CropError("video_unreadable", "Could not read video frames.")
    return [Shot(start_frame=0, end_frame=total, start_time=0.0, end_time=round(total / fps, 3))]


def pick_main_face(
    faces: Sequence[FaceBox],
    *,
    area_ratio: float = MAIN_FACE_AREA_RATIO,
) -> FaceBox | None:
    """Return the main face if it is alone or at least `area_ratio` (2x) larger than any other."""
    if not faces:
        return None
    if len(faces) == 1:
        return faces[0]
    ranked = sorted(faces, key=lambda f: f.area, reverse=True)
    if ranked[0].area >= area_ratio * ranked[1].area:
        return ranked[0]
    return None


def detect_faces_in_video(
    video_path: Path,
    *,
    sample_every: int = SAMPLE_EVERY_N_FRAMES,
    score_threshold: float = FACE_SCORE_THRESHOLD,
    start_frame: int = 0,
    end_frame: int | None = None,
    model_path: Path = YUNET_MODEL_PATH,
) -> tuple[list[FaceSample], int, int]:
    """Check every `sample_every`th frame with YuNet and return `(samples, width, height)`."""
    if sample_every < 1:
        raise ValueError("sample_every must be >= 1")
    if not video_path.exists() or not video_path.is_file():
        raise CropError("video_missing", "Video file was not found.")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise CropError("video_unreadable", "Could not open video file.")

    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if width <= 0 or height <= 0:
            raise CropError("video_unreadable", "Could not read video dimensions.")

        if width > _MAX_DETECT_WIDTH:
            scale = _MAX_DETECT_WIDTH / width
            det_w = _MAX_DETECT_WIDTH
            det_h = max(1, round(height * scale))
        else:
            scale = 1.0
            det_w, det_h = width, height

        detector = load_yunet_detector(
            (det_w, det_h),
            score_threshold=score_threshold,
            model_path=model_path,
        )
        detector.setInputSize((det_w, det_h))

        limit = total if end_frame is None else min(end_frame, total)
        if start_frame > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)

        samples: list[FaceSample] = []
        frame_idx = start_frame
        while frame_idx < limit:
            if (frame_idx - start_frame) % sample_every != 0:
                if not cap.grab():
                    break
                frame_idx += 1
                continue

            ok, frame = cap.read()
            if not ok:
                break

            detect_frame = (
                cv2.resize(frame, (det_w, det_h)) if scale != 1.0 else frame
            )
            _, detections = detector.detect(detect_frame)
            boxes: list[FaceBox] = []
            if detections is not None:
                inv = 1.0 / scale
                for row in detections:
                    x, y, w, h = (
                        float(row[0]) * inv,
                        float(row[1]) * inv,
                        float(row[2]) * inv,
                        float(row[3]) * inv,
                    )
                    score = float(row[-1])
                    if score >= score_threshold and w > 0 and h > 0:
                        boxes.append(FaceBox(x=x, y=y, w=w, h=h, score=score))

            samples.append(
                FaceSample(
                    frame_idx=frame_idx,
                    faces=tuple(boxes),
                    main_face=pick_main_face(boxes),
                )
            )
            frame_idx += 1
    finally:
        cap.release()

    return samples, width, height


def choose_shot_layouts(
    shots: Sequence[Shot],
    samples: Sequence[FaceSample],
    *,
    min_face_ratio: float = MIN_FACE_RATIO_FOR_CROP,
) -> list[ShotPlan]:
    """Use face-follow `crop` when a main face appears in >=70% of checks; else `blur`."""
    plans: list[ShotPlan] = []
    for shot in shots:
        shot_samples = tuple(
            s for s in samples if shot.start_frame <= s.frame_idx < shot.end_frame
        )
        if not shot_samples:
            plans.append(ShotPlan(shot=shot, layout="blur", face_ratio=0.0, samples=()))
            continue
        hits = sum(1 for s in shot_samples if s.main_face is not None)
        ratio = hits / len(shot_samples)
        layout: Literal["crop", "blur"] = (
            "crop" if round(ratio, 6) >= min_face_ratio else "blur"
        )
        plans.append(
            ShotPlan(
                shot=shot,
                layout=layout,
                face_ratio=round(ratio, 4),
                samples=shot_samples,
            )
        )
    return plans


def compute_vertical_crop_size(frame_w: int, frame_h: int) -> tuple[int, int]:
    """Return even `(crop_w, crop_h)` with 9:16 aspect ratio fitting inside the frame."""
    target_aspect = 9.0 / 16.0
    if frame_w / frame_h > target_aspect:
        crop_h = frame_h
        crop_w = min(frame_w, round(frame_h * target_aspect))
    else:
        crop_w = frame_w
        crop_h = min(frame_h, round(frame_w / target_aspect))
    crop_w = max(2, crop_w - (crop_w % 2))
    crop_h = max(2, crop_h - (crop_h % 2))
    return crop_w, crop_h


def _interpolate_target_x(
    frame_idx: int,
    keyframes: Sequence[tuple[int, float]],
    default_x: float,
) -> float:
    if not keyframes:
        return default_x
    if frame_idx <= keyframes[0][0]:
        return keyframes[0][1]
    if frame_idx >= keyframes[-1][0]:
        return keyframes[-1][1]
    for idx in range(len(keyframes) - 1):
        f0, x0 = keyframes[idx]
        f1, x1 = keyframes[idx + 1]
        if f0 <= frame_idx <= f1:
            if f1 == f0:
                return x1
            ratio = (frame_idx - f0) / (f1 - f0)
            return x0 + (x1 - x0) * ratio
    return keyframes[-1][1]


def smooth_crop_path(
    plans: Sequence[ShotPlan],
    frame_w: int,
    frame_h: int,
    *,
    fps: float = 30.0,
    deadband_ratio: float = DEADBAND_RATIO,
    alpha: float = SMOOTH_ALPHA,
    max_speed_per_sec: float = MAX_SPEED_PER_SEC,
) -> list[FrameCrop]:
    """Generate per-frame crop boxes: 5% deadband, 20% lerp, 15%/s cap, jump only at cuts."""
    if fps <= 0:
        raise ValueError("fps must be positive")
    crop_w, crop_h = compute_vertical_crop_size(frame_w, frame_h)
    max_x = float(max(0, frame_w - crop_w))
    y_top = max(0, (frame_h - crop_h) // 2)
    default_x = max_x / 2.0

    deadband = deadband_ratio * crop_w
    max_step = (max_speed_per_sec * crop_w) / fps

    results: list[FrameCrop] = []
    for plan in plans:
        shot = plan.shot
        if plan.layout == "blur":
            for frame_idx in range(shot.start_frame, shot.end_frame):
                results.append(
                    FrameCrop(
                        frame_idx=frame_idx,
                        layout="blur",
                        x=0,
                        y=0,
                        w=frame_w,
                        h=frame_h,
                    )
                )
            continue

        keyframes: list[tuple[int, float]] = []
        for s in plan.samples:
            if s.main_face is not None:
                raw_x = s.main_face.center_x - crop_w / 2.0
                clamped_x = max(0.0, min(max_x, raw_x))
                keyframes.append((s.frame_idx, clamped_x))

        current_x: float | None = None
        for frame_idx in range(shot.start_frame, shot.end_frame):
            target_x = _interpolate_target_x(frame_idx, keyframes, default_x)
            if current_x is None:
                # Scene cut: jump immediately to the new shot's speaker position.
                current_x = target_x
            else:
                delta = target_x - current_x
                if abs(delta) >= deadband:
                    step = delta * alpha
                    step = max(-max_step, min(max_step, step))
                    current_x = max(0.0, min(max_x, current_x + step))

            results.append(
                FrameCrop(
                    frame_idx=frame_idx,
                    layout="crop",
                    x=round(current_x),
                    y=y_top,
                    w=crop_w,
                    h=crop_h,
                )
            )

    return results


def build_manual_crop_path(
    start_frame: int,
    end_frame: int,
    frame_w: int,
    frame_h: int,
    *,
    crop_x: float = 0.5,
) -> list[FrameCrop]:
    """Fixed 9:16 crop positioned horizontally by `crop_x` (`0.0` left .. `1.0` right)."""
    clamped = max(0.0, min(1.0, float(crop_x)))
    crop_w, crop_h = compute_vertical_crop_size(frame_w, frame_h)
    max_x = max(0, frame_w - crop_w)
    x = round(max_x * clamped)
    y = max(0, (frame_h - crop_h) // 2)
    return [
        FrameCrop(frame_idx=i, layout="crop", x=x, y=y, w=crop_w, h=crop_h)
        for i in range(start_frame, end_frame)
    ]


def build_full_blur_path(
    start_frame: int,
    end_frame: int,
    frame_w: int,
    frame_h: int,
) -> list[FrameCrop]:
    """Full-frame blurred-background layout for every frame in `[start_frame, end_frame)`."""
    return [
        FrameCrop(frame_idx=i, layout="blur", x=0, y=0, w=frame_w, h=frame_h)
        for i in range(start_frame, end_frame)
    ]


def plan_crop_override(
    crop_mode: str,
    start_frame: int,
    end_frame: int,
    frame_w: int,
    frame_h: int,
    *,
    crop_x: float = 0.5,
) -> list[FrameCrop] | None:
    """Return fixed crop path for `manual`/`full`, or `None` when `crop_mode == 'auto'`."""
    if crop_mode == "auto":
        return None
    if crop_mode == "manual":
        return build_manual_crop_path(
            start_frame, end_frame, frame_w, frame_h, crop_x=crop_x
        )
    if crop_mode == "full":
        return build_full_blur_path(start_frame, end_frame, frame_w, frame_h)
    raise CropError(
        "invalid_crop_mode",
        "Crop mode must be auto, manual, or full.",
    )
