from __future__ import annotations

from collections.abc import Sequence

from app.pipeline.transcribe import Sentence

CHUNK_SECONDS = 12 * 60.0  # 12 minutes
CHUNK_OVERLAP_SECONDS = 60.0  # 1 minute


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
