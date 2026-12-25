from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.crop import (
    YUNET_MODEL_PATH,
    CropError,
    load_yunet_detector,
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
