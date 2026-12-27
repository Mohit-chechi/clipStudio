from __future__ import annotations

import gc
import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import DATA_DIR, settings

WHISPER_CACHE_DIR = DATA_DIR / "models" / "whisper"


@dataclass(frozen=True)
class Word:
    i: int
    start: float
    end: float
    text: str
    probability: float


@dataclass(frozen=True)
class Sentence:
    id: int
    start: float
    end: float
    text: str
    start_word_i: int
    end_word_i: int


@dataclass(frozen=True)
class TranscriptResult:
    transcript_path: Path
    words: list[Word]
    sentences: list[Sentence]
    duration: float
    elapsed_seconds: float


SENTENCE_PAUSE_SECONDS = 0.8
MAX_SENTENCE_WORDS = 40
MIN_TRANSCRIPT_WORDS = 50
_SENTENCE_END_CHARS = (".", "?", "!", "\u0964", "\u0965")  # includes the Hindi full stops


class TranscribeError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract_audio(work_path: Path, video_dir: Path) -> Path:
    """Extract mono 16 kHz PCM WAV audio (`audio.wav`) from `work.mp4`."""
    if not work_path.exists() or not work_path.is_file():
        raise TranscribeError("video_missing", "Working video file was not found.")

    audio_path = video_dir / "audio.wav"
    tmp_path = video_dir / "audio.tmp.wav"

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(work_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(tmp_path),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise TranscribeError(
                "audio_extract_failed",
                "Could not extract audio from this video.",
            )
        tmp_path.replace(audio_path)
    except FileNotFoundError as exc:
        tmp_path.unlink(missing_ok=True)
        raise TranscribeError(
            "ffmpeg_missing",
            "Video processing tool (ffmpeg) is not installed.",
        ) from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return audio_path


def _default_model_factory(
    model_name: str,
    device: str,
    compute_type: str,
    download_root: Path,
) -> Any:
    from faster_whisper import WhisperModel

    download_root.mkdir(parents=True, exist_ok=True)
    return WhisperModel(
        model_name,
        device=device,
        compute_type=compute_type,
        download_root=str(download_root),
    )


def transcribe_audio(
    audio_path: Path,
    *,
    model_name: str | None = None,
    device: str | None = None,
    compute_type: str | None = None,
    download_root: Path = WHISPER_CACHE_DIR,
    on_progress: Callable[[float], None] | None = None,
    model_factory: Callable[..., Any] | None = None,
    language: str | None = "en",
    hotwords: str | None = None,
) -> tuple[list[Word], float]:
    """Stream-transcribe `audio_path` with word timings. `language=None` means auto-detect."""
    if not audio_path.exists() or not audio_path.is_file():
        raise TranscribeError("audio_missing", "Audio file was not found.")

    default_model = settings.whisper_model
    if language != "en" and default_model.endswith(".en"):
        default_model = settings.whisper_model_multi  # ".en" models only understand English
    chosen_model = model_name or default_model
    chosen_device = device or settings.whisper_device
    chosen_compute = compute_type or settings.whisper_compute_type
    factory = model_factory or _default_model_factory

    model = factory(chosen_model, chosen_device, chosen_compute, download_root)
    segments: Any = None
    info: Any = None
    words: list[Word] = []
    duration = 0.0

    try:
        options: dict[str, Any] = {"word_timestamps": True, "vad_filter": True}
        if hotwords and hotwords.strip():
            options["hotwords"] = hotwords.strip()
        segments, info = model.transcribe(str(audio_path), language=language, **options)
        # Spoken Hindi is sometimes auto-detected as Urdu, which writes a different script.
        if language is None and getattr(info, "language", "") == "ur":
            segments, info = model.transcribe(str(audio_path), language="hi", **options)

        duration = float(getattr(info, "duration", 0.0) or 0.0)
        last_end = 0.0

        for seg in segments:
            seg_words = getattr(seg, "words", None) or []
            for raw_word in seg_words:
                text = str(getattr(raw_word, "word", "")).strip()
                if not text:
                    continue
                start = max(last_end, float(raw_word.start))
                end = max(start, float(raw_word.end))
                prob = float(getattr(raw_word, "probability", 0.0))
                words.append(
                    Word(
                        i=len(words),
                        start=round(start, 3),
                        end=round(end, 3),
                        text=text,
                        probability=round(max(0.0, min(1.0, prob)), 3),
                    )
                )
                last_end = end

            if on_progress is not None and duration > 0:
                pct = max(0.0, min(100.0, (float(seg.end) / duration) * 100.0))
                on_progress(pct)

        if on_progress is not None:
            on_progress(100.0)
    finally:
        # Release model references and trigger GC so RAM/VRAM returns immediately.
        segments = None
        info = None
        model = None
        gc.collect()

    return words, duration


def save_transcript(video_dir: Path, words: list[Word]) -> Path:
    """Atomically write `transcript.json` with `words: [{i, start, end, text, probability}]`."""
    video_dir.mkdir(parents=True, exist_ok=True)
    out_path = video_dir / "transcript.json"
    tmp_path = video_dir / "transcript.tmp.json"
    payload = {"words": [asdict(w) for w in words]}

    try:
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return out_path


def load_transcript(transcript_path: Path) -> list[Word]:
    """Read words back from `transcript.json`."""
    data = json.loads(transcript_path.read_text(encoding="utf-8"))
    raw_words = data.get("words") or []
    return [
        Word(
            i=int(w["i"]),
            start=float(w["start"]),
            end=float(w["end"]),
            text=str(w["text"]),
            probability=float(w["probability"]),
        )
        for w in raw_words
    ]


def _ends_sentence(text: str) -> bool:
    stripped = text.strip().rstrip("\"'”’)]}")
    return stripped.endswith(_SENTENCE_END_CHARS)


def build_sentences(words: list[Word]) -> list[Sentence]:
    """Group words into sentences, splitting on `.`/`?`/`!`, pause > 0.8 s, or 40 words."""
    if not words:
        return []

    sentences: list[Sentence] = []
    group: list[Word] = []

    def _flush() -> None:
        if not group:
            return
        sentences.append(
            Sentence(
                id=len(sentences),
                start=group[0].start,
                end=group[-1].end,
                text=" ".join(w.text for w in group),
                start_word_i=group[0].i,
                end_word_i=group[-1].i,
            )
        )
        group.clear()

    for word in words:
        if group:
            prev = group[-1]
            pause = round(word.start - prev.end, 6)
            if (
                _ends_sentence(prev.text)
                or pause > SENTENCE_PAUSE_SECONDS
                or len(group) >= MAX_SENTENCE_WORDS
            ):
                _flush()
        group.append(word)

    _flush()
    return sentences


def ensure_enough_speech(
    words: list[Word],
    *,
    min_words: int = MIN_TRANSCRIPT_WORDS,
) -> None:
    """Stop with a clear message when a video has fewer than 50 spoken words."""
    if len(words) < min_words:
        raise TranscribeError(
            "too_little_speech",
            "This video has too little speech to make clips.",
        )


def transcribe_video(
    video_dir: Path,
    *,
    model_name: str | None = None,
    device: str | None = None,
    compute_type: str | None = None,
    download_root: Path = WHISPER_CACHE_DIR,
    on_progress: Callable[[float], None] | None = None,
    model_factory: Callable[..., Any] | None = None,
    enforce_min_words: bool = True,
    min_words: int = MIN_TRANSCRIPT_WORDS,
    language: str | None = "en",
    hotwords: str | None = None,
) -> TranscriptResult:
    """Extract audio (if needed), transcribe, guard >=50 words, save JSON, build sentences."""
    t0 = time.perf_counter()
    work_path = video_dir / "work.mp4"
    audio_path = video_dir / "audio.wav"
    if not audio_path.exists():
        audio_path = extract_audio(work_path, video_dir)

    words, duration = transcribe_audio(
        audio_path,
        model_name=model_name,
        device=device,
        compute_type=compute_type,
        download_root=download_root,
        on_progress=on_progress,
        model_factory=model_factory,
        language=language,
        hotwords=hotwords,
    )
    if enforce_min_words:
        ensure_enough_speech(words, min_words=min_words)

    transcript_path = save_transcript(video_dir, words)
    sentences = build_sentences(words)
    elapsed = time.perf_counter() - t0
    return TranscriptResult(
        transcript_path=transcript_path,
        words=words,
        sentences=sentences,
        duration=duration,
        elapsed_seconds=elapsed,
    )
