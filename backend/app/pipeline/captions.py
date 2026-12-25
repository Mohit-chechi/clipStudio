from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.pipeline.transcribe import Word

MAX_CAPTION_WORDS = 4
MAX_CAPTION_CHARS = 20
CAPTION_PAUSE_SECONDS = 0.5
PLAY_RES_X = 1080
PLAY_RES_Y = 1920
ASS_YELLOW = "&H000AD6FF&"  # #FFD60A in ASS BGR order
ASS_CYAN = "&H00C8B832&"    # #32B8C8 in ASS BGR order
ASS_WHITE = "&H00FFFFFF&"
ASS_BLACK = "&H00000000&"
ASS_DARK_BOX = "&H40101010&"
_BREAK_PUNCT = (".", ",", "?", "!", ";", ":")

CaptionStyle = Literal["bold_pop", "boxed", "clean"]


@dataclass(frozen=True)
class CaptionStyleSpec:
    name: str
    font_name: str
    font_size: int
    primary_color: str
    highlight_color: str
    outline_color: str
    back_color: str
    bold: int
    border_style: int
    outline: int
    shadow: int


CAPTION_STYLES: dict[CaptionStyle, CaptionStyleSpec] = {
    "bold_pop": CaptionStyleSpec(
        name="Bold Pop",
        font_name="Montserrat ExtraBold",
        font_size=76,
        primary_color=ASS_WHITE,
        highlight_color=ASS_YELLOW,
        outline_color=ASS_BLACK,
        back_color="&H80000000&",
        bold=0,
        border_style=1,
        outline=7,
        shadow=2,
    ),
    "boxed": CaptionStyleSpec(
        name="Boxed",
        font_name="Inter",
        font_size=62,
        primary_color=ASS_WHITE,
        highlight_color=ASS_YELLOW,
        outline_color=ASS_DARK_BOX,
        back_color=ASS_DARK_BOX,
        bold=-1,  # ASS true: picks Inter-Bold.ttf
        border_style=3,
        outline=16,
        shadow=0,
    ),
    "clean": CaptionStyleSpec(
        name="Clean",
        font_name="Inter SemiBold",
        font_size=54,
        primary_color=ASS_WHITE,
        highlight_color=ASS_CYAN,
        outline_color=ASS_BLACK,
        back_color="&H80000000&",
        bold=0,
        border_style=1,
        outline=3,
        shadow=1,
    ),
}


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
    style: CaptionStyle = "bold_pop",
    highlight_color: str | None = None,
) -> str:
    """Build 1080x1920 ASS content with one timed Dialogue line per spoken word."""
    if style not in CAPTION_STYLES:
        raise ValueError(f"Unknown caption style: {style}")
    spec = CAPTION_STYLES[style]
    active_color = highlight_color or spec.highlight_color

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
            f"Style: Default,{spec.font_name},{spec.font_size},{spec.primary_color},"
            f"{active_color},{spec.outline_color},{spec.back_color},"
            f"{spec.bold},0,0,0,100,100,0,0,{spec.border_style},{spec.outline},"
            f"{spec.shadow},2,90,90,420,1"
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
                f"{{\\c{active_color}}}{tok}{{\\r}}" if pos == idx else tok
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
    *,
    style: CaptionStyle = "bold_pop",
) -> Path:
    """Atomically write ASS captions for `[clip_start, clip_end]` starting at zero."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    content = build_ass_content(words, clip_start, clip_end, style=style)
    try:
        tmp_path.write_text(content, encoding="utf-8-sig")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path
