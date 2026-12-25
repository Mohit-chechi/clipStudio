from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.config import VIDEOS_DIR, SettingsError
from app.pipeline.ingest import IngestError, get_video_dir, ingest
from app.pipeline.select import save_clips, select_clips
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


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "ingest":
            return _cmd_ingest(args.target)
        if args.command == "transcribe":
            return _cmd_transcribe(args.video_id)
        if args.command == "select":
            return _cmd_select(args.video_id, args.count, args.length)
    except (IngestError, TranscribeError, LLMProviderError, SettingsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
