from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.pipeline.transcribe import Word

MAX_CAPTION_WORDS = 4
MAX_CAPTION_CHARS = 20
CAPTION_PAUSE_SECONDS = 0.5
PLAY_RES_X = 1080
PLAY_RES_Y = 1920
ASS_YELLOW = "&H000AD6FF&"  # #FFD60A in ASS BGR order
ASS_WHITE = "&H00FFFFFF&"
ASS_BLACK = "&H00000000&"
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


def format_ass_time(seconds: float) -> str:
    """Format seconds as ASS timestamp `H:MM:SS.cc` (clamped >= 0)."""
    total_cs = max(0, round(seconds * 100))
    hours, rem = divmod(total_cs, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return (
        text.replace("\r", " ")
        .replace("\n", " ")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\\", "/")
        .strip()
    )


def build_ass_content(
    words: Sequence[Word],
    clip_start: float,
    clip_end: float,
    *,
    highlight_color: str = ASS_YELLOW,
) -> str:
    """Build 1080x1920 ASS content with one timed Dialogue line per spoken word."""
    clip_words = [
        w for w in words if w.end > clip_start and w.start < clip_end
    ]
    groups = group_caption_words(clip_words)

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {PLAY_RES_X}",
        f"PlayResY: {PLAY_RES_Y}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        (
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding"
        ),
        (
            f"Style: Default,Montserrat ExtraBold,72,{ASS_WHITE},{highlight_color},"
            f"{ASS_BLACK},&H80000000&,0,0,0,0,100,100,0,0,1,6,0,2,90,90,420,1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for group in groups:
        safe_tokens = [_escape_ass_text(w.text) for w in group.words]
        for idx, word in enumerate(group.words):
            rel_start = max(0.0, word.start - clip_start)
            rel_end = max(rel_start + 0.01, word.end - clip_start)
            # Avoid brief flicker between adjacent words inside the same group.
            if idx + 1 < len(group.words):
                next_start = max(rel_start, group.words[idx + 1].start - clip_start)
                if 0 < (next_start - rel_end) <= 0.25:
                    rel_end = next_start
            if clip_end > clip_start:
                rel_end = min(rel_end, max(rel_start + 0.01, clip_end - clip_start))

            parts = [
                f"{{\\c{highlight_color}}}{tok}{{\\r}}" if pos == idx else tok
                for pos, tok in enumerate(safe_tokens)
            ]
            lines.append(
                f"Dialogue: 0,{format_ass_time(rel_start)},{format_ass_time(rel_end)},"
                f"Default,,0,0,0,,{' '.join(parts)}"
            )

    return "\n".join(lines) + "\n"


def write_ass_captions(
    words: Sequence[Word],
    clip_start: float,
    clip_end: float,
    output_path: Path,
) -> Path:
    """Atomically write ASS captions for `[clip_start, clip_end]` starting at zero."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    content = build_ass_content(words, clip_start, clip_end)
    try:
        tmp_path.write_text(content, encoding="utf-8-sig")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path
