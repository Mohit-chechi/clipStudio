from __future__ import annotations

import difflib
import re

_DEVANAGARI_RE = re.compile("[\u0900-\u097F]")


def has_devanagari(text: str) -> bool:
    """True when the text contains Hindi (Devanagari) letters."""
    return bool(_DEVANAGARI_RE.search(text or ""))


def safe_edits(old_words: dict[int, str], new_words: list[str]) -> dict[str, str]:
    """Turn the AI's corrected words into caption edits, refusing risky answers."""
    if len(new_words) != len(old_words):
        raise ValueError("The AI changed the number of words. Nothing was saved.")
    edits: dict[str, str] = {}
    for (index, old), new in zip(old_words.items(), new_words, strict=True):
        new = new.strip()
        if not new or new == old:
            continue
        close = difflib.SequenceMatcher(None, old.lower(), new.lower()).ratio()
        if close >= 0.5:  # a spelling fix, not a different word
            edits[str(index)] = new
    return edits
