from __future__ import annotations

import re

_DEVANAGARI_RE = re.compile("[\u0900-\u097F]")


def has_devanagari(text: str) -> bool:
    """True when the text contains Hindi (Devanagari) letters."""
    return bool(_DEVANAGARI_RE.search(text or ""))
