from __future__ import annotations

import pytest

from app.pipeline.select import chunk_sentences
from app.pipeline.transcribe import Sentence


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
