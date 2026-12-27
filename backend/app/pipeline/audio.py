from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from app.pipeline.transcribe import Sentence


def read_mono(path: Path, rate: int = 8000) -> np.ndarray:
    """Read the sound of any media file as one channel of 16-bit samples."""
    done = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(rate),
            "-f",
            "s16le",
            "-",
        ],
        capture_output=True,
        check=True,
        shell=False,
    )
    return np.frombuffer(done.stdout, dtype=np.int16)


def loud_seconds(samples: np.ndarray, rate: int = 8000) -> list[int]:
    """Seconds that are clearly louder than usual (laughter, excitement, claps)."""
    seconds = samples.size // rate
    if seconds == 0:
        return []
    blocks = samples[: seconds * rate].astype(float).reshape(seconds, rate)
    level = np.sqrt((blocks**2).mean(axis=1))
    usual = float(np.median(level))
    return [i for i, v in enumerate(level) if v > usual * 1.8 and v > 500]


def peaks(samples: np.ndarray, bars: int = 400) -> list[float]:
    """Heights from 0 to 1 for drawing a waveform."""
    if samples.size == 0 or bars <= 0:
        return []
    parts = np.array_split(np.abs(samples.astype(np.int32)), min(bars, samples.size))
    heights = np.array([p.max() for p in parts], dtype=float)
    top = float(heights.max()) or 1.0
    return [round(float(h / top), 3) for h in heights]


def mark_loud_sentence_ids(
    sentences: Sequence[Sentence],
    loud_secs: Sequence[int],
) -> set[int]:
    """Return IDs of sentences that overlap at least one loud second."""
    if not sentences or not loud_secs:
        return set()
    loud_set = set(loud_secs)
    hits: set[int] = set()
    for sentence in sentences:
        start_s = int(sentence.start)
        end_s = int(sentence.end)
        if any(sec in loud_set for sec in range(start_s, end_s + 1)):
            hits.add(sentence.id)
    return hits
