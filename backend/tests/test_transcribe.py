from __future__ import annotations

import itertools
import json
import subprocess
import weakref
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.pipeline.transcribe import (
    MIN_TRANSCRIPT_WORDS,
    TranscribeError,
    Word,
    build_sentences,
    ensure_enough_speech,
    extract_audio,
    load_transcript,
    save_transcript,
    transcribe_audio,
    transcribe_video,
)


def _make_work_mp4(output: Path) -> Path:
    res = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=2:size=320x180:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-ar",
            "48000",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert res.returncode == 0, f"ffmpeg failed: {res.stderr}"
    return output


def test_extract_audio_produces_mono_16khz_wav(tmp_path: Path) -> None:
    work = _make_work_mp4(tmp_path / "work.mp4")

    wav = extract_audio(work, tmp_path)

    assert wav == tmp_path / "audio.wav"
    assert wav.exists()
    assert not (tmp_path / "audio.tmp.wav").exists()

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            str(wav),
        ],
        capture_output=True,
        text=True,
        check=False,
        shell=False,
    )
    assert probe.returncode == 0
    streams = json.loads(probe.stdout)["streams"]
    assert len(streams) == 1
    audio = streams[0]
    assert audio["codec_type"] == "audio"
    assert audio["codec_name"] == "pcm_s16le"
    assert audio["channels"] == 1
    assert audio["sample_rate"] == "16000"


def test_extract_audio_missing_and_invalid_cleanup(tmp_path: Path) -> None:
    with pytest.raises(TranscribeError) as exc_info:
        extract_audio(tmp_path / "missing.mp4", tmp_path)
    assert exc_info.value.code == "video_missing"

    bad = tmp_path / "bad.mp4"
    bad.write_text("not a video", encoding="utf-8")
    with pytest.raises(TranscribeError) as exc_info:
        extract_audio(bad, tmp_path)
    assert exc_info.value.code == "audio_extract_failed"
    assert not (tmp_path / "audio.tmp.wav").exists()
    assert not (tmp_path / "audio.wav").exists()


def test_transcribe_audio_streams_segments_reports_progress_and_flags(
    tmp_path: Path,
) -> None:
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF")

    captured: dict[str, Any] = {}
    progress_seen: list[float] = []

    class _FakeModel:
        def transcribe(self, path: str, **kwargs: Any) -> tuple[Any, Any]:
            captured["path"] = path
            captured["kwargs"] = kwargs

            def _gen() -> Any:
                yield SimpleNamespace(
                    end=5.0,
                    words=[
                        SimpleNamespace(start=0.5, end=0.9, word=" Hello,", probability=0.98),
                        SimpleNamespace(start=0.85, end=1.2, word=" world!", probability=0.91),
                        SimpleNamespace(start=1.2, end=1.3, word="   ", probability=0.5),
                    ],
                )
                yield SimpleNamespace(
                    end=9.5,
                    words=[
                        SimpleNamespace(start=5.5, end=6.1, word=" Next", probability=0.99),
                        SimpleNamespace(start=6.1, end=6.5, word="line.", probability=0.95),
                    ],
                )

            return _gen(), SimpleNamespace(duration=10.0)

    def _factory(model: str, device: str, compute: str, root: Path) -> _FakeModel:
        captured["model"] = (model, device, compute, root)
        return _FakeModel()

    words, duration = transcribe_audio(
        wav,
        model_name="small.en",
        device="cpu",
        compute_type="int8",
        download_root=tmp_path / "models",
        on_progress=progress_seen.append,
        model_factory=_factory,
    )

    assert captured["kwargs"] == {
        "language": "en",
        "word_timestamps": True,
        "vad_filter": True,
    }
    assert duration == 10.0
    assert [w.text for w in words] == ["Hello,", "world!", "Next", "line."]
    assert [w.i for w in words] == [0, 1, 2, 3]
    # Monotonic non-overlapping timestamps
    for prev, curr in itertools.pairwise(words):
        assert prev.start <= prev.end <= curr.start <= curr.end
    assert progress_seen == [50.0, 95.0, 100.0]


def test_transcribe_audio_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(TranscribeError) as exc_info:
        transcribe_audio(tmp_path / "missing.wav")
    assert exc_info.value.code == "audio_missing"


def test_save_and_load_transcript_round_trip(tmp_path: Path) -> None:
    words = [
        Word(i=0, start=0.12, end=0.45, text="Hello,", probability=0.98),
        Word(i=1, start=0.5, end=0.92, text="café!", probability=0.87),
    ]

    path = save_transcript(tmp_path, words)

    assert path == tmp_path / "transcript.json"
    assert not (tmp_path / "transcript.tmp.json").exists()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert list(raw.keys()) == ["words"]
    assert list(raw["words"][0].keys()) == ["i", "start", "end", "text", "probability"]
    assert load_transcript(path) == words


def test_build_sentences_splits_on_punctuation_pause_and_40_words() -> None:
    assert build_sentences([]) == []

    # 1. Punctuation split (including closing quote), exact 0.8s stays together, 0.81s splits
    words = [
        Word(i=0, start=0.0, end=0.5, text="First", probability=1.0),
        Word(i=1, start=0.5, end=0.9, text='sentence."', probability=1.0),
        Word(i=2, start=1.0, end=1.4, text="Wait", probability=1.0),
        Word(i=3, start=2.2, end=2.5, text="here", probability=1.0),  # 0.8s pause -> same
        Word(i=4, start=3.31, end=3.6, text="New", probability=1.0),  # 0.81s pause -> split
        Word(i=5, start=3.6, end=4.0, text="thought?", probability=1.0),
        Word(i=6, start=4.0, end=4.3, text="Yes!", probability=1.0),
    ]
    sents = build_sentences(words)
    assert [s.id for s in sents] == [0, 1, 2, 3]
    assert [s.text for s in sents] == [
        'First sentence."',
        "Wait here",
        "New thought?",
        "Yes!",
    ]
    assert sents[0].start == 0.0 and sents[0].end == 0.9
    assert sents[1].start_word_i == 2 and sents[1].end_word_i == 3

    # 2. 40-word cap split
    long_words = [
        Word(i=idx, start=idx * 0.2, end=idx * 0.2 + 0.15, text=f"w{idx}", probability=1.0)
        for idx in range(45)
    ]
    long_sents = build_sentences(long_words)
    assert len(long_sents) == 2
    assert long_sents[0].end_word_i - long_sents[0].start_word_i + 1 == 40
    assert long_sents[1].end_word_i - long_sents[1].start_word_i + 1 == 5


def test_ensure_enough_speech_requires_at_least_50_words() -> None:
    def _make_words(count: int) -> list[Word]:
        return [
            Word(i=idx, start=idx * 0.3, end=idx * 0.3 + 0.2, text="hi", probability=1.0)
            for idx in range(count)
        ]

    for count in (0, MIN_TRANSCRIPT_WORDS - 1):
        with pytest.raises(TranscribeError) as exc_info:
            ensure_enough_speech(_make_words(count))
        assert exc_info.value.code == "too_little_speech"
        assert (
            exc_info.value.message
            == "This video has too little speech to make clips."
        )

    ensure_enough_speech(_make_words(MIN_TRANSCRIPT_WORDS))


def test_transcribe_audio_releases_model_on_success_and_error(tmp_path: Path) -> None:
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF")

    refs: list[weakref.ReferenceType[Any]] = []

    class _OkModel:
        def transcribe(self, path: str, **kwargs: Any) -> tuple[Any, Any]:
            return iter([]), SimpleNamespace(duration=1.0)

    class _BoomModel:
        def transcribe(self, path: str, **kwargs: Any) -> tuple[Any, Any]:
            raise RuntimeError("boom")

    def _ok_factory(*args: Any) -> _OkModel:
        m = _OkModel()
        refs.append(weakref.ref(m))
        return m

    def _boom_factory(*args: Any) -> _BoomModel:
        m = _BoomModel()
        refs.append(weakref.ref(m))
        return m

    transcribe_audio(wav, model_factory=_ok_factory)
    assert refs[0]() is None

    with pytest.raises(RuntimeError, match="boom"):
        transcribe_audio(wav, model_factory=_boom_factory)
    assert refs[1]() is None


def test_transcribe_video_saves_or_guards(tmp_path: Path) -> None:
    wav = tmp_path / "audio.wav"
    wav.write_bytes(b"RIFF")

    def _make_factory(count: int) -> Any:
        class _Model:
            def transcribe(self, path: str, **kwargs: Any) -> tuple[Any, Any]:
                words = [
                    SimpleNamespace(
                        start=idx * 0.3,
                        end=idx * 0.3 + 0.2,
                        word=f"word{idx}" + ("." if idx == count - 1 else ""),
                        probability=0.9,
                    )
                    for idx in range(count)
                ]
                return iter([SimpleNamespace(end=count * 0.3, words=words)]), SimpleNamespace(
                    duration=count * 0.3
                )

        return lambda *args: _Model()

    with pytest.raises(TranscribeError) as exc_info:
        transcribe_video(tmp_path, model_factory=_make_factory(10))
    assert exc_info.value.code == "too_little_speech"
    assert not (tmp_path / "transcript.json").exists()

    result = transcribe_video(tmp_path, model_factory=_make_factory(55))
    assert result.transcript_path == tmp_path / "transcript.json"
    assert result.transcript_path.exists()
    assert len(result.words) == 55
    assert len(result.sentences) == 2
    assert result.elapsed_seconds >= 0
