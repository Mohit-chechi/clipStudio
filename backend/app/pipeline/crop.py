from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2

from app.config import PROJECT_ROOT

YUNET_MODEL_PATH = (
    PROJECT_ROOT / "backend" / "assets" / "face_detection_yunet_2023mar.onnx"
)
_MIN_MODEL_BYTES = 10_000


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
