from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
from scenedetect import ContentDetector, detect

from app.config import PROJECT_ROOT

YUNET_MODEL_PATH = (
    PROJECT_ROOT / "backend" / "assets" / "face_detection_yunet_2023mar.onnx"
)
_MIN_MODEL_BYTES = 10_000


@dataclass(frozen=True)
class Shot:
    start_frame: int
    end_frame: int
    start_time: float
    end_time: float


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
            start_frame=start_tc.get_frames(),
            end_frame=end_tc.get_frames(),
            start_time=round(start_tc.get_seconds(), 3),
            end_time=round(end_tc.get_seconds(), 3),
        )
        for start_tc, end_tc in scenes
        if end_tc.get_frames() > start_tc.get_frames()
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
