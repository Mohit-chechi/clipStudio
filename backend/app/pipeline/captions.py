from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.pipeline.transcribe import Word

MAX_CAPTION_WORDS = 4
MAX_CAPTION_CHARS = 20
CAPTION_PAUSE_SECONDS = 0.5
_BREAK_PUNCT = (".", ",", "?", "!", ";", ":")


@dataclass(frozen=True)
class CaptionGroup:
    words: tuple[Word, ...]
    start: float
    end: float
    text: str


def _ends_with_break_punct(text: str) -> bool:
    stripped = text.strip().rstrip("\"'”’)]}")
    return stripped.endswith(_BREAK_PUNCT)


def group_caption_words(
    words: Sequence[Word],
    *,
    max_words: int = MAX_CAPTION_WORDS,
    max_chars: int = MAX_CAPTION_CHARS,
    pause_seconds: float = CAPTION_PAUSE_SECONDS,
) -> list[CaptionGroup]:
    """Group timed words into punchy caption lines (<=4 words, <=20 chars, punct/pause breaks)."""
    if not words:
        return []

    groups: list[CaptionGroup] = []
    current: list[Word] = []

    def _flush() -> None:
        if not current:
            return
        groups.append(
            CaptionGroup(
                words=tuple(current),
                start=current[0].start,
                end=current[-1].end,
                text=" ".join(w.text for w in current),
            )
        )
        current.clear()

    for word in words:
        if current:
            prev = current[-1]
            pause = round(word.start - prev.end, 6)
            candidate_len = len(" ".join([w.text for w in current] + [word.text]))
            if (
                len(current) >= max_words
                or candidate_len > max_chars
                or _ends_with_break_punct(prev.text)
                or pause > pause_seconds
            ):
                _flush()
        current.append(word)

    _flush()
    return groups
