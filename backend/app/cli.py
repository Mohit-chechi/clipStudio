from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence
from pathlib import Path

from app.auth import AuthError, create_user
from app.config import VIDEOS_DIR, SettingsError, settings
from app.db import DB_PATH, get_engine, init_db
from app.ops import backup_database, cleanup_old_sources, default_backup_path
from app.pipeline.captions import (
    CAPTION_STYLES,
    CaptionPosition,
    CaptionStyle,
    wrap_headline,
    write_ass_captions,
    write_srt_captions,
)
from app.pipeline.crop import CropError
from app.pipeline.ingest import IngestError, get_video_dir, ingest
from app.pipeline.render import RenderError, burn_in_captions, render_tracked_vertical
from app.pipeline.select import save_clips, select_clips
from app.pipeline.thumbnail import ThumbnailError, render_thumbnail, select_best_frames
from app.pipeline.transcribe import (
    TranscribeError,
    build_sentences,
    ensure_enough_speech,
    load_transcript,
    transcribe_video,
)
from app.providers.llm_base import LENGTH_CHOICES, LLMProviderError, get_clip_provider


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="ClipStudio command-line pipeline",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser(
        "ingest",
        help="Copy a local video file or download a YouTube link into data/videos/<id>/",
    )
    ingest_parser.add_argument(
        "target",
        help="Path to a local video file or an https:// YouTube link",
    )

    transcribe_parser = subparsers.add_parser(
        "transcribe",
        help="Transcribe an ingested video ID into transcript.json",
    )
    transcribe_parser.add_argument(
        "video_id",
        help="32-character video ID under data/videos/",
    )

    select_parser = subparsers.add_parser(
        "select",
        help="Find, score, and save ranked clips in clips.json",
    )
    select_parser.add_argument(
        "video_id",
        help="32-character video ID under data/videos/",
    )
    select_parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="Maximum clips to keep (2 to 10)",
    )
    select_parser.add_argument(
        "--length",
        choices=tuple(LENGTH_CHOICES.keys()),
        default="medium",
        help="Target clip length preset",
    )

    run_parser = subparsers.add_parser(
        "run",
        help="Run the full pipeline: get video, transcribe, choose, render, caption, thumbnails",
    )
    run_parser.add_argument(
        "target",
        help="Path to a local video file or an https:// YouTube link",
    )
    run_parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="Maximum clips to keep (2 to 10)",
    )
    run_parser.add_argument(
        "--length",
        choices=tuple(LENGTH_CHOICES.keys()),
        default="medium",
        help="Target clip length preset",
    )
    run_parser.add_argument(
        "--style",
        choices=tuple(CAPTION_STYLES.keys()),
        default="bold_pop",
        help="Caption style preset",
    )
    run_parser.add_argument(
        "--position",
        choices=("lower", "middle"),
        default="lower",
        help="Vertical caption placement",
    )

    create_user_parser = subparsers.add_parser(
        "create-user",
        help="Create a private user account (there is no public sign-up)",
    )
    create_user_parser.add_argument(
        "username",
        help="Username (3-32 chars: letters, numbers, '.', '_', '-')",
    )

    cleanup_parser = subparsers.add_parser(
        "cleanup-sources",
        help="Delete original source.* videos older than N days (default 7)",
    )
    cleanup_parser.add_argument("--days", type=int, default=7, help="Age threshold in days")
    cleanup_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List matching source files without deleting them",
    )

    backup_parser = subparsers.add_parser(
        "backup-db",
        help="Create a safe WAL-consistent backup copy of data/app.db",
    )
    backup_parser.add_argument(
        "--output",
        default="",
        help="Destination path for backup (default: data/backups/app-<timestamp>.db)",
    )
    return parser


def _cmd_ingest(target: str) -> int:
    last_pct = -10

    def _on_progress(pct: float) -> None:
        nonlocal last_pct
        rounded = int(pct)
        if rounded == 100 or rounded - last_pct >= 10:
            last_pct = rounded
            print(f"Downloading {rounded}%", flush=True)

    result = ingest(
        target,
        base_dir=VIDEOS_DIR,
        on_status=lambda msg: print(msg, flush=True),
        on_progress=_on_progress,
    )
    print("\nReady!")
    print(f"  ID:       {result.video_id}")
    print(f"  Source:   {result.source_type}")
    print(f"  Title:    {result.title}")
    print(f"  Folder:   {result.video_dir}")
    print(f"  Duration: {result.duration:.1f}s")
    print(f"  Size:     {result.width}x{result.height} @ {result.fps} fps")
    print(f"  Files:    {result.source_path.name}, {result.work_path.name}, {result.preview_path.name}")
    return 0


def _cmd_transcribe(video_id: str) -> int:
    video_dir = get_video_dir(video_id, base_dir=VIDEOS_DIR)
    last_pct = -1

    def _on_progress(pct: float) -> None:
        nonlocal last_pct
        rounded = int(pct)
        if rounded != last_pct:
            last_pct = rounded
            print(f"Transcribing {rounded}%", flush=True)

    result = transcribe_video(video_dir, on_progress=_on_progress)
    print("\nTranscript ready!")
    print(f"  Words:     {len(result.words)}")
    print(f"  Sentences: {len(result.sentences)}")
    print(f"  Time:      {result.elapsed_seconds:.2f}s")
    print(f"  Saved:     {result.transcript_path}")
    print("\nFirst 5 sentences:")
    for sentence in result.sentences[:5]:
        print(f"  [{sentence.id}] ({sentence.start:.2f}s -> {sentence.end:.2f}s) {sentence.text}")
    return 0


def _cmd_select(video_id: str, count: int, length_key: str) -> int:
    if not 2 <= count <= 10:
        print("Error: --count must be between 2 and 10.", file=sys.stderr)
        return 1
    video_dir = get_video_dir(video_id, base_dir=VIDEOS_DIR)
    transcript_path = video_dir / "transcript.json"
    if not transcript_path.exists():
        print("Error: No transcript.json found. Run transcribe first.", file=sys.stderr)
        return 1

    words = load_transcript(transcript_path)
    ensure_enough_speech(words)
    sentences = build_sentences(words)
    provider = get_clip_provider()
    clips = select_clips(
        words,
        sentences,
        provider,
        count=count,
        length=LENGTH_CHOICES[length_key],
        video_duration=words[-1].end if words else None,
    )
    out_path = save_clips(video_dir, clips)

    if not clips:
        print("No clips met the length and quality rules.")
        return 0
    if len(clips) == 1:
        print("Only 1 good moment matched the rules:")
    else:
        print(f"Found {len(clips)} ranked clip(s):")
    for idx, clip in enumerate(clips, start=1):
        print(
            f"\n#{idx}  {clip.start:.1f}s -> {clip.end:.1f}s ({clip.end - clip.start:.1f}s)  "
            f"Clip potential: {clip.score:.1f}/100  "
            f"(Hook {clip.hook}, Pacing {clip.pacing:.1f}, Engagement {clip.engagement})"
        )
        print(f"    Headline: {clip.headline}")
        print(f"    Why:      {clip.reason}")
    print(f"\nSaved: {out_path}")
    return 0


def _cmd_run(
    target: str,
    count: int,
    length_key: str,
    style: CaptionStyle,
    position: CaptionPosition,
) -> int:
    if not 2 <= count <= 10:
        print("Error: --count must be between 2 and 10.", file=sys.stderr)
        return 1

    # Fail fast before downloading/transcribing if LLM configuration is missing.
    provider = get_clip_provider()
    if provider.name in ("gemini", "ollama"):
        settings.require_for(provider.name)

    print("1/5 Getting your video...", flush=True)
    last_dl_pct = -10

    def _on_dl_progress(pct: float) -> None:
        nonlocal last_dl_pct
        rounded = int(pct)
        if rounded == 100 or rounded - last_dl_pct >= 10:
            last_dl_pct = rounded
            print(f"    Downloading {rounded}%", flush=True)

    ingested = ingest(
        target,
        base_dir=VIDEOS_DIR,
        on_status=lambda msg: print(f"    {msg}", flush=True),
        on_progress=_on_dl_progress,
    )
    video_dir = ingested.video_dir

    print("2/5 Writing the transcript...", flush=True)
    last_tr_pct = -1

    def _on_tr_progress(pct: float) -> None:
        nonlocal last_tr_pct
        rounded = int(pct)
        if rounded != last_tr_pct:
            last_tr_pct = rounded
            print(f"    Transcribing {rounded}%", flush=True)

    transcript = transcribe_video(video_dir, on_progress=_on_tr_progress)
    print(
        f"    {len(transcript.words)} words, {len(transcript.sentences)} sentences "
        f"({transcript.elapsed_seconds:.2f}s)",
        flush=True,
    )

    print("3/5 Finding the best moments...", flush=True)
    clips = select_clips(
        transcript.words,
        transcript.sentences,
        provider,
        count=count,
        length=LENGTH_CHOICES[length_key],
        video_duration=ingested.duration,
    )
    clips_json = save_clips(video_dir, clips)
    if not clips:
        print("No clips met the length and quality rules.")
        print(f"Saved: {clips_json}")
        return 0
    if len(clips) == 1:
        print("    Only 1 good moment matched the rules.")
    else:
        print(f"    Kept {len(clips)} ranked clip(s).")

    print("4/5 Making vertical clips with captions...", flush=True)
    rendered_items: list[tuple[int, str, float, Path, Path, Path]] = []
    for idx, clip in enumerate(clips, start=1):
        clip_dir = video_dir / "clips" / f"clip_{idx:02d}"
        clip_dir.mkdir(parents=True, exist_ok=True)
        raw_path = clip_dir / "raw.mp4"
        ass_path = clip_dir / "captions.ass"
        final_mp4 = clip_dir / "clip.mp4"
        srt_path = clip_dir / "captions.srt"
        thumb_path = clip_dir / "thumbnail.jpg"

        print(f"    Clip #{idx}: {clip.headline} ({clip.start:.1f}s -> {clip.end:.1f}s)", flush=True)
        render_tracked_vertical(ingested.work_path, clip.start, clip.end, raw_path)
        write_ass_captions(
            transcript.words,
            clip.start,
            clip.end,
            ass_path,
            style=style,
            caption_position=position,
            headline=clip.headline,
        )
        burn_in_captions(raw_path, ass_path, final_mp4)
        write_srt_captions(transcript.words, clip.start, clip.end, srt_path)

        # Pick clean frames BEFORE captions/headline are drawn.
        candidates = select_best_frames(raw_path, clip_dir / "frames", keep=3)
        headline_lines = wrap_headline(clip.headline)
        line1 = headline_lines[0] if headline_lines else clip.headline
        line2 = headline_lines[1] if len(headline_lines) > 1 else ""
        render_thumbnail(
            candidates[0].path,
            thumb_path,
            line1=line1,
            line2=line2,
            position="top",
        )
        raw_path.unlink(missing_ok=True)
        rendered_items.append((idx, clip.headline, clip.score, final_mp4, srt_path, thumb_path))

    print("5/5 Finished!")
    print(f"  Video ID: {ingested.video_id}")
    print(f"  Folder:   {video_dir}")
    print(f"  Clips JSON: {clips_json}")
    for idx, headline, score, mp4_path, srt_path, thumb_path in rendered_items:
        print(f"\n  #{idx}  Clip potential: {score:.1f}/100 — {headline}")
        print(f"      Video: {mp4_path}")
        print(f"      SRT:   {srt_path}")
        print(f"      Thumb: {thumb_path}")
    return 0


def _cmd_create_user(username: str) -> int:
    password = getpass.getpass("Password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: Passwords do not match.", file=sys.stderr)
        return 1
    engine = init_db(get_engine())
    user = create_user(engine, username, password)
    print(f"Created user '{user.username}' (id: {user.id}).")
    return 0


def _cmd_cleanup_sources(days: int, dry_run: bool) -> int:
    removed = cleanup_old_sources(VIDEOS_DIR, max_age_days=days, dry_run=dry_run)
    verb = "Would delete" if dry_run else "Deleted"
    print(f"{verb} {len(removed)} source file(s) older than {days} day(s).")
    for p in removed:
        print(f"  {p}")
    return 0


def _cmd_backup_db(output: str) -> int:
    dest = Path(output) if output.strip() else default_backup_path()
    saved = backup_database(DB_PATH, dest)
    print(f"Database backed up to: {saved}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "ingest":
            return _cmd_ingest(args.target)
        if args.command == "transcribe":
            return _cmd_transcribe(args.video_id)
        if args.command == "select":
            return _cmd_select(args.video_id, args.count, args.length)
        if args.command == "run":
            return _cmd_run(
                args.target,
                args.count,
                args.length,
                args.style,
                args.position,
            )
        if args.command == "create-user":
            return _cmd_create_user(args.username)
        if args.command == "cleanup-sources":
            return _cmd_cleanup_sources(args.days, args.dry_run)
        if args.command == "backup-db":
            return _cmd_backup_db(args.output)
    except (
        AuthError,
        IngestError,
        TranscribeError,
        LLMProviderError,
        SettingsError,
        RenderError,
        CropError,
        ThumbnailError,
        FileNotFoundError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
