from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.pipeline.ingest import (
    IngestError,
    create_video_dir,
    generate_video_id,
    get_video_dir,
    validate_video_id,
)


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
