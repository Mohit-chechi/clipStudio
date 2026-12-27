"""A re-render must refresh the thumbnail and keep the text the user typed."""

import json
from pathlib import Path
from types import SimpleNamespace

from sqlmodel import Session as DBSession

from app.db import create_db_engine, init_db
from app.models import Clip, Job, User, Video
from app.worker import WorkerDeps, render_clip_job


def _setup(tmp_path: Path):
    engine = create_db_engine(tmp_path / "app.db")
    init_db(engine)
    with DBSession(engine) as db:
        user = User(username="demo", password_hash="x")
        db.add(user)
        db.flush()
        video = Video(user_id=user.id, source_type="upload")
        db.add(video)
        db.flush()
        clip = Clip(
            video_id=video.id,
            start=0.0,
            end=30.0,
            headline="Old headline",
            thumb_choice="frame_2.jpg",
            thumb_text=json.dumps({"line1": "MY TEXT", "line2": "", "position": "middle"}),
        )
        db.add(clip)
        db.commit()
        job = Job(video_id=video.id, clip_id=clip.id, type="render_clip")
        db.add(job)
        db.commit()
        db.refresh(job)
        db.refresh(clip)
    return engine, job, clip.id


def _deps(tmp_path: Path, frames_fn, thumb_calls: list) -> WorkerDeps:
    def _write(path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"data")
        return path

    def _thumb(frame: Path, out: Path, **kwargs) -> Path:
        thumb_calls.append((frame.name, kwargs))
        return _write(out)

    return WorkerDeps(
        videos_dir=tmp_path / "videos",
        load_transcript=lambda _path: [],
        render_tracked_vertical=lambda _w, _s, _e, out, **_kw: _write(out),
        write_ass_captions=lambda _w, _s, _e, out, **_kw: _write(out),
        burn_in_captions=lambda _raw, _ass, out: _write(out),
        normalize_loudness=lambda _src, out: _write(out),
        write_srt_captions=lambda _w, _s, _e, out: _write(out),
        select_best_frames=frames_fn,
        render_thumbnail=_thumb,
    )


def test_rerender_refreshes_thumbnail_and_keeps_user_text(tmp_path: Path) -> None:
    engine, job, clip_id = _setup(tmp_path)

    def _frames(raw: Path, frames_dir: Path, keep: int = 3):
        assert raw.name == "raw_rerender.mp4"
        frames_dir.mkdir(parents=True, exist_ok=True)
        return [SimpleNamespace(path=frames_dir / f"frame_{i}.jpg") for i in (1, 2, 3)]

    calls: list = []
    render_clip_job(engine, job, deps=_deps(tmp_path, _frames, calls))

    assert calls == [("frame_2.jpg", {"line1": "MY TEXT", "line2": "", "position": "middle"})]
    with DBSession(engine) as db:
        clip = db.get(Clip, clip_id)
        assert clip.thumb_choice == "frame_2.jpg"
        assert clip.thumb_path.endswith("thumbnail.jpg")
        assert clip.version == 2


def test_rerender_still_succeeds_if_thumbnail_fails(tmp_path: Path) -> None:
    engine, job, clip_id = _setup(tmp_path)

    def _broken(*_args, **_kwargs):
        raise RuntimeError("no face model")

    render_clip_job(engine, job, deps=_deps(tmp_path, _broken, []))

    with DBSession(engine) as db:
        assert db.get(Clip, clip_id).version == 2
