from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.config import VIDEOS_DIR, SettingsError
from app.pipeline.ingest import IngestError, get_video_dir, ingest
from app.pipeline.transcribe import TranscribeError, transcribe_video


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


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "ingest":
            return _cmd_ingest(args.target)
        if args.command == "transcribe":
            return _cmd_transcribe(args.video_id)
    except (IngestError, TranscribeError, SettingsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
