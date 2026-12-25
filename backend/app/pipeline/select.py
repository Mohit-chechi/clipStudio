from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.pipeline.transcribe import Sentence, Word

CHUNK_SECONDS = 12 * 60.0  # 12 minutes
CHUNK_OVERLAP_SECONDS = 60.0  # 1 minute
LEAD_IN_SECONDS = 0.15
TAIL_OUT_SECONDS = 0.30
MAX_OVERLAP_RATIO = 0.30


@dataclass(frozen=True)
class ClipCandidate:
    start: float
    end: float
    headline: str
    reason: str
    description: str
    hashtags: list[str]
    hook: int
    engagement: int
    start_sentence: int
    end_sentence: int
    score: float = 0.0


def chunk_sentences(
    sentences: Sequence[Sentence],
    *,
    chunk_seconds: float = CHUNK_SECONDS,
    overlap_seconds: float = CHUNK_OVERLAP_SECONDS,
) -> list[list[Sentence]]:
    """Split sentences into 12-minute windows overlapping by 1 minute.

    Original sentence IDs are preserved inside every chunk.
    """
    if chunk_seconds <= 0:
        raise ValueError("chunk_seconds must be positive")
    if overlap_seconds < 0 or overlap_seconds >= chunk_seconds:
        raise ValueError("overlap_seconds must be >= 0 and < chunk_seconds")
    if not sentences:
        return []

    items = list(sentences)
    chunks: list[list[Sentence]] = []
    start_idx = 0
    total = len(items)

    while start_idx < total:
        window_start = items[start_idx].start
        window_end = window_start + chunk_seconds

        end_idx = start_idx + 1
        while end_idx < total and items[end_idx].start < window_end:
            end_idx += 1

        chunks.append(items[start_idx:end_idx])
        if end_idx >= total:
            break

        next_start_time = window_end - overlap_seconds
        next_start_idx = start_idx + 1
        while next_start_idx < end_idx and items[next_start_idx].end <= next_start_time:
            next_start_idx += 1

        start_idx = next_start_idx

    return chunks


def sentences_to_time_range(
    start_sentence: int,
    end_sentence: int,
    sentences: Sequence[Sentence],
    words: Sequence[Word],
    *,
    video_duration: float | None = None,
) -> tuple[float, float]:
    """Turn sentence IDs into `(start, end)` padded by -0.15s / +0.30s without clipping neighbours."""
    if start_sentence > end_sentence:
        raise ValueError("start_sentence must be <= end_sentence")

    sent_by_id = {s.id: s for s in sentences}
    if start_sentence not in sent_by_id or end_sentence not in sent_by_id:
        raise ValueError(
            f"Unknown sentence range: {start_sentence}..{end_sentence}"
        )

    ordered_words = list(words)
    pos_by_i = {w.i: idx for idx, w in enumerate(ordered_words)}
    first_i = sent_by_id[start_sentence].start_word_i
    last_i = sent_by_id[end_sentence].end_word_i
    if first_i not in pos_by_i or last_i not in pos_by_i:
        raise ValueError("Sentence word indexes were not found in transcript words")

    first_pos = pos_by_i[first_i]
    last_pos = pos_by_i[last_i]
    first_word = ordered_words[first_pos]
    last_word = ordered_words[last_pos]

    start = max(0.0, first_word.start - LEAD_IN_SECONDS)
    if first_pos > 0:
        prev_word = ordered_words[first_pos - 1]
        start = max(start, prev_word.end)

    end = last_word.end + TAIL_OUT_SECONDS
    if last_pos + 1 < len(ordered_words):
        next_word = ordered_words[last_pos + 1]
        end = min(end, next_word.start)
    if video_duration is not None:
        end = min(end, float(video_duration))

    end = max(start, end)
    return round(start, 3), round(end, 3)


def overlap_ratio(
    a_start: float,
    a_end: float,
    b_start: float,
    b_end: float,
) -> float:
    """Overlap duration divided by the shorter clip's duration (0.0 to 1.0)."""
    inter = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0.0:
        return 0.0
    shorter = min(a_end - a_start, b_end - b_start)
    if shorter <= 0.0:
        return 1.0
    return inter / shorter


def filter_bad_clips(
    candidates: Sequence[ClipCandidate],
    length: tuple[int, int],
    *,
    max_overlap: float = MAX_OVERLAP_RATIO,
) -> list[ClipCandidate]:
    """Drop clips outside `length` or overlapping a higher-scored clip by more than 30%."""
    min_len, max_len = length
    in_range = [
        c
        for c in candidates
        if min_len <= round(c.end - c.start, 6) <= max_len
    ]
    ranked = sorted(
        in_range,
        key=lambda c: (-c.score, -c.hook, c.start),
    )

    kept: list[ClipCandidate] = []
    for candidate in ranked:
        overlaps = any(
            round(
                overlap_ratio(candidate.start, candidate.end, k.start, k.end),
                6,
            )
            > max_overlap
            for k in kept
        )
        if not overlaps:
            kept.append(candidate)

    return kept
