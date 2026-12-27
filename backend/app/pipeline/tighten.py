"""Find the parts of a clip worth keeping, and move word times to match."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Protocol

FILLERS = frozenset({"um", "umm", "uh", "uhh", "hmm", "अं", "उम्म", "हम्म"})
MAX_PAUSE = 0.6
PAD = 0.12


class TimedWord(Protocol):
    i: int
    start: float
    end: float
    text: str


def is_filler_word(text: str) -> bool:
    return text.strip(" .,!?।").lower() in FILLERS


def keep_intervals(
    words: Sequence[TimedWord],
    *,
    drop_fillers: bool = False,
) -> list[tuple[float, float]]:
    spoken = [
        w for w in words
        if not (drop_fillers and is_filler_word(w.text))
    ]
    if not spoken:
        return []
    ranges: list[list[float]] = [[max(0.0, spoken[0].start - PAD), spoken[0].end + PAD]]
    for previous, word in pairwise(spoken):
        dropped_between = word.i - previous.i > 1
        if word.start - previous.end > MAX_PAUSE or dropped_between:
            start = max(ranges[-1][1], word.start - PAD)
            ranges.append([start, word.end + PAD])
        else:
            ranges[-1][1] = word.end + PAD
    return [(round(a, 3), round(b, 3)) for a, b in ranges]


def new_time(old: float, ranges: Sequence[tuple[float, float]]) -> float:
    """Where a moment lands after the other parts are cut out."""
    kept = 0.0
    for start, end in ranges:
        if old < start:
            break
        kept += min(old, end) - start
    return round(kept, 3)
