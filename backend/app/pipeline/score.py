from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.pipeline.transcribe import Word

IDEAL_WPM_MIN = 150.0
IDEAL_WPM_MAX = 190.0
PAUSE_THRESHOLD_SECONDS = 0.5


@dataclass(frozen=True)
class ClipScore:
    wpm: float
    wpm_score: float
    pause_seconds: float
    pause_score: float
    pacing: float
    hook: float
    engagement: float
    score: float


def clamp_score(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


def words_in_clip(
    words: Sequence[Word],
    start: float,
    end: float,
) -> list[Word]:
    return [w for w in words if w.start >= start and w.end <= end]


def calculate_wpm_score(word_count: int, clip_seconds: float) -> tuple[float, float]:
    """100 for 150–190 WPM, minus 1 for each word/min outside that range (clamped 0–100)."""
    if clip_seconds <= 0:
        return 0.0, 0.0
    wpm = (word_count / clip_seconds) * 60.0
    if wpm < IDEAL_WPM_MIN:
        raw = 100.0 - (IDEAL_WPM_MIN - wpm)
    elif wpm > IDEAL_WPM_MAX:
        raw = 100.0 - (wpm - IDEAL_WPM_MAX)
    else:
        raw = 100.0
    return round(wpm, 1), round(clamp_score(raw), 1)


def calculate_pause_score(
    clip_words: Sequence[Word],
    clip_seconds: float,
) -> tuple[float, float]:
    """100 minus 200 * (seconds in pauses > 0.5 s / clip seconds), clamped 0–100."""
    if clip_seconds <= 0:
        return 0.0, 0.0
    pause_seconds = 0.0
    for idx in range(1, len(clip_words)):
        gap = round(clip_words[idx].start - clip_words[idx - 1].end, 6)
        if gap > PAUSE_THRESHOLD_SECONDS:
            pause_seconds += gap
    raw = 100.0 - 200.0 * (pause_seconds / clip_seconds)
    return round(pause_seconds, 3), round(clamp_score(raw), 1)


def score_clip(
    words: Sequence[Word],
    start: float,
    end: float,
    *,
    hook: float,
    engagement: float,
) -> ClipScore:
    """Compute pacing and overall Clip potential score (all values clamped 0–100)."""
    clip_seconds = end - start
    clip_words = words_in_clip(words, start, end)

    wpm, wpm_score = calculate_wpm_score(len(clip_words), clip_seconds)
    pause_seconds, pause_score = calculate_pause_score(clip_words, clip_seconds)

    pacing = clamp_score(0.6 * wpm_score + 0.4 * pause_score)
    hook_c = clamp_score(hook)
    engagement_c = clamp_score(engagement)
    total = clamp_score(0.40 * hook_c + 0.35 * pacing + 0.25 * engagement_c)

    return ClipScore(
        wpm=wpm,
        wpm_score=wpm_score,
        pause_seconds=pause_seconds,
        pause_score=pause_score,
        pacing=round(pacing, 1),
        hook=round(hook_c, 1),
        engagement=round(engagement_c, 1),
        score=round(total, 1),
    )
