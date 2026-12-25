from __future__ import annotations

import pytest

from app.pipeline.select import (
    ClipCandidate,
    chunk_sentences,
    filter_bad_clips,
    overlap_ratio,
    sentences_to_time_range,
)
from app.pipeline.transcribe import Sentence, Word


def _make_sentences(count: int, step_seconds: float = 30.0) -> list[Sentence]:
    return [
        Sentence(
            id=i,
            start=i * step_seconds,
            end=i * step_seconds + (step_seconds - 1.0),
            text=f"Sentence {i}.",
            start_word_i=i * 5,
            end_word_i=i * 5 + 4,
        )
        for i in range(count)
    ]


def test_chunk_sentences_empty_and_short_video() -> None:
    assert chunk_sentences([]) == []

    short = _make_sentences(10, step_seconds=30.0)  # 0..299s (5 min)
    chunks = chunk_sentences(short)
    assert len(chunks) == 1
    assert [s.id for s in chunks[0]] == list(range(10))


def test_chunk_sentences_25_minute_video_overlaps_by_1_minute() -> None:
    # 50 sentences x 30s = 1500s (25 minutes)
    sents = _make_sentences(50, step_seconds=30.0)
    chunks = chunk_sentences(sents)

    assert len(chunks) == 3

    # Chunk 0: 0..690s starts (0..12 min)
    assert chunks[0][0].id == 0
    assert chunks[0][-1].start < 720.0

    # Overlap between chunk 0 and chunk 1 must cover ~60s (11..12 min)
    overlap_0_1 = {s.id for s in chunks[0]} & {s.id for s in chunks[1]}
    assert len(overlap_0_1) >= 2
    assert min(s.start for s in chunks[1]) <= 660.0

    # Overlap between chunk 1 and chunk 2 must also exist
    overlap_1_2 = {s.id for s in chunks[1]} & {s.id for s in chunks[2]}
    assert len(overlap_1_2) >= 2

    # Every sentence ID appears in at least one chunk, and final chunk reaches the end
    covered = {s.id for c in chunks for s in c}
    assert covered == set(range(50))
    assert chunks[-1][-1].id == 49


def test_chunk_sentences_validates_window_args() -> None:
    sents = _make_sentences(2)
    with pytest.raises(ValueError):
        chunk_sentences(sents, chunk_seconds=0)
    with pytest.raises(ValueError):
        chunk_sentences(sents, chunk_seconds=60, overlap_seconds=60)
    with pytest.raises(ValueError):
        chunk_sentences(sents, chunk_seconds=60, overlap_seconds=-1)


def test_chunk_sentences_handles_single_huge_sentence_without_looping() -> None:
    sents = [
        Sentence(id=0, start=0.0, end=900.0, text="Huge 0.", start_word_i=0, end_word_i=39),
        Sentence(id=1, start=900.0, end=950.0, text="Next 1.", start_word_i=40, end_word_i=44),
    ]
    chunks = chunk_sentences(sents)
    assert len(chunks) == 2
    assert [s.id for s in chunks[0]] == [0]
    assert [s.id for s in chunks[1]] == [1]


def test_sentences_to_time_range_pads_and_avoids_neighbours() -> None:
    words = [
        Word(i=0, start=0.05, end=1.0, text="Prev.", probability=1.0),
        Word(i=1, start=2.0, end=2.5, text="Hook", probability=1.0),
        Word(i=2, start=2.6, end=35.0, text="end.", probability=1.0),
        Word(i=3, start=36.0, end=37.0, text="Next.", probability=1.0),
    ]
    sents = [
        Sentence(id=0, start=0.05, end=1.0, text="Prev.", start_word_i=0, end_word_i=0),
        Sentence(id=1, start=2.0, end=35.0, text="Hook end.", start_word_i=1, end_word_i=2),
        Sentence(id=2, start=36.0, end=37.0, text="Next.", start_word_i=3, end_word_i=3),
    ]

    # Plenty of room -> full -0.15s / +0.30s padding
    assert sentences_to_time_range(1, 1, sents, words) == (1.85, 35.3)

    # Video boundaries clamp to 0.0 and video_duration
    assert sentences_to_time_range(0, 0, sents, words) == (0.0, 1.3)
    assert sentences_to_time_range(2, 2, sents, words, video_duration=37.1) == (35.85, 37.1)

    # Tight neighbours clamp so neighbouring words are never cut into
    tight_words = [
        Word(i=0, start=1.0, end=1.95, text="Prev.", probability=1.0),
        Word(i=1, start=2.0, end=10.0, text="Clip.", probability=1.0),
        Word(i=2, start=10.1, end=11.0, text="Next.", probability=1.0),
    ]
    tight_sents = [
        Sentence(id=0, start=1.0, end=1.95, text="Prev.", start_word_i=0, end_word_i=0),
        Sentence(id=1, start=2.0, end=10.0, text="Clip.", start_word_i=1, end_word_i=1),
        Sentence(id=2, start=10.1, end=11.0, text="Next.", start_word_i=2, end_word_i=2),
    ]
    assert sentences_to_time_range(1, 1, tight_sents, tight_words) == (1.95, 10.1)

    with pytest.raises(ValueError):
        sentences_to_time_range(2, 1, sents, words)
    with pytest.raises(ValueError):
        sentences_to_time_range(0, 99, sents, words)


def _cand(start: float, end: float, score: float, label: str = "c") -> ClipCandidate:
    return ClipCandidate(
        start=start,
        end=end,
        headline=label,
        reason="Good moment.",
        description="Desc.",
        hashtags=["#a", "#b", "#c"],
        hook=int(score),
        engagement=int(score),
        start_sentence=0,
        end_sentence=1,
        score=score,
    )


def test_filter_bad_clips_removes_wrong_lengths_and_overlaps() -> None:
    assert overlap_ratio(0, 30, 21, 51) == pytest.approx(0.3)

    candidates = [
        _cand(0, 19.9, 99, "too_short"),
        _cand(0, 60.1, 98, "too_long"),
        _cand(0, 30, 80, "best"),
        _cand(15, 45, 70, "overlap_50pct_drop"),
        _cand(21, 51, 60, "overlap_30pct_keep"),
        _cand(100, 160, 75, "exact_max_keep"),
        _cand(110, 140, 65, "subclip_inside_better_drop"),
        _cand(200, 230, 50, "exact_min_keep"),
    ]

    kept = filter_bad_clips(candidates, length=(30, 60))
    assert [c.headline for c in kept] == [
        "best",
        "exact_max_keep",
        "overlap_30pct_keep",
        "exact_min_keep",
    ]

    # 31% overlap is dropped
    slightly_over = [_cand(0, 100, 90, "winner"), _cand(69, 169, 80, "overlap_31pct")]
    assert [c.headline for c in filter_bad_clips(slightly_over, length=(30, 100))] == [
        "winner"
    ]
