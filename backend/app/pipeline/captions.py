from __future__ import annotations

import re
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.pipeline.text import has_devanagari
from app.pipeline.transcribe import Word

MAX_CAPTION_WORDS = 4
MAX_CAPTION_CHARS = 20
CAPTION_PAUSE_SECONDS = 0.5
PLAY_RES_X = 1080
PLAY_RES_Y = 1920
CAPTION_SAFE_MARGIN_X = 90
CAPTION_MARGIN_BOTTOM = 420
HEADLINE_MARGIN_TOP = 220
HEADLINE_FONT_NAME = "Montserrat ExtraBold"
HEADLINE_FONT_SIZE = 58
HEADLINE_OUTLINE = 6
HEADLINE_SHADOW = 2
MAX_HEADLINE_LINES = 2
HEADLINE_MAX_CHARS_PER_LINE = 24
ASS_YELLOW = "&H000AD6FF&"  # #FFD60A in ASS BGR order
ASS_CYAN = "&H00C8B832&"    # #32B8C8 in ASS BGR order
ASS_LIME = "&H006AD9B8&"    # #B8D96A in ASS BGR order
ASS_WHITE = "&H00FFFFFF&"
ASS_BLACK = "&H00000000&"
ASS_DARK_BOX = "&H40101010&"
ASS_SOFT_BOX = "&H66121E3D&"
_BREAK_PUNCT = (".", ",", "?", "!", ";", ":", "\u0964", "\u0965")
DEVANAGARI_FONT_NAME = "Poppins ExtraBold"
DEVANAGARI_SIZE_SCALE = 1.35  # Poppins has tall line spacing, so it looks small without this

CaptionStyle = Literal["bold_pop", "boxed", "clean", "neon_lime", "minimal"]
CaptionPosition = Literal["lower", "middle"]
_POSITION_LAYOUT: dict[CaptionPosition, tuple[int, int]] = {
    "lower": (2, CAPTION_MARGIN_BOTTOM),  # bottom-center, ~420 px above bottom
    "middle": (5, 0),                     # middle-center
}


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
    "neon_lime": CaptionStyleSpec(
        name="Neon Lime",
        font_name="Montserrat ExtraBold",
        font_size=74,
        primary_color=ASS_WHITE,
        highlight_color=ASS_LIME,
        outline_color=ASS_BLACK,
        back_color="&H80000000&",
        bold=0,
        border_style=1,
        outline=7,
        shadow=2,
    ),
    "minimal": CaptionStyleSpec(
        name="Minimal Box",
        font_name="Inter SemiBold",
        font_size=56,
        primary_color=ASS_WHITE,
        highlight_color=ASS_LIME,
        outline_color=ASS_SOFT_BOX,
        back_color=ASS_SOFT_BOX,
        bold=0,
        border_style=3,
        outline=12,
        shadow=0,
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


def wrap_headline(
    text: str,
    *,
    max_chars_per_line: int = HEADLINE_MAX_CHARS_PER_LINE,
    max_lines: int = MAX_HEADLINE_LINES,
) -> list[str]:
    """Escape and wrap a top headline to at most `max_lines` lines."""
    if max_chars_per_line < 4 or max_lines < 1:
        raise ValueError("Headline limits must allow at least 1 line of 4+ chars.")
    cleaned = " ".join(_escape_ass_text(text).split())
    if not cleaned:
        return []

    wrapped = textwrap.wrap(
        cleaned,
        width=max_chars_per_line,
        break_long_words=True,
        break_on_hyphens=False,
    )
    if len(wrapped) <= max_lines:
        return wrapped

    kept = wrapped[: max_lines - 1]
    remaining = " ".join(wrapped[max_lines - 1 :])
    limit = max_chars_per_line - 3
    last_line = remaining[:limit].rstrip()
    if " " in last_line:
        word_cut = last_line.rsplit(" ", 1)[0].rstrip()
        if word_cut:
            last_line = word_cut
    kept.append(f"{last_line}...")
    return kept


_HEX_COLOR_RE = re.compile(r"^#([0-9A-Fa-f]{6})$")


def hex_to_ass_color(value: str | None) -> str | None:
    """Convert `#RRGGBB` to ASS BGR `&H00BBGGRR&`, or None if invalid/blank."""
    if not value:
        return None
    match = _HEX_COLOR_RE.fullmatch(value.strip())
    if not match:
        return None
    raw = match.group(1)
    r, g, b = raw[0:2], raw[2:4], raw[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}&"


def build_ass_content(
    words: Sequence[Word],
    clip_start: float,
    clip_end: float,
    *,
    style: CaptionStyle = "bold_pop",
    caption_position: CaptionPosition = "lower",
    headline: str | None = None,
    highlight_color: str | None = None,
    highlight_word_indices: set[int] | None = None,
    play_res_x: int = PLAY_RES_X,
    play_res_y: int = PLAY_RES_Y,
) -> str:
    """Build ASS content (`1080x1920` default) with one timed Dialogue line per spoken word."""
    if style not in CAPTION_STYLES:
        raise ValueError(f"Unknown caption style: {style}")
    if caption_position not in _POSITION_LAYOUT:
        raise ValueError(f"Unknown caption position: {caption_position}")
    spec = CAPTION_STYLES[style]
    alignment, margin_v = _POSITION_LAYOUT[caption_position]
    if play_res_y != PLAY_RES_Y and caption_position == "lower":
        margin_v = max(60, round(play_res_y * 0.10))
    scale_res = min(play_res_x / PLAY_RES_X, play_res_y / PLAY_RES_Y) if (play_res_x, play_res_y) != (PLAY_RES_X, PLAY_RES_Y) else 1.0
    if play_res_x > play_res_y:
        scale_res = max(0.75, scale_res)
    active_color = highlight_color or spec.highlight_color
    headline_margin_top = round(HEADLINE_MARGIN_TOP * (play_res_y / PLAY_RES_Y)) if play_res_y != PLAY_RES_Y else HEADLINE_MARGIN_TOP
    headline_lines = wrap_headline(headline) if headline else []
    clip_duration = max(0.0, clip_end - clip_start)
    include_headline = bool(headline_lines) and clip_duration > 0

    clip_words = [
        w for w in words if w.end > clip_start and w.start < clip_end
    ]
    groups = group_caption_words(clip_words)

    # Montserrat and Inter have no Hindi letters, so switch font when Hindi is present.
    all_text = " ".join([headline or "", *(w.text for g in groups for w in g.words)])
    hindi = has_devanagari(all_text)
    caption_font = DEVANAGARI_FONT_NAME if hindi else spec.font_name
    headline_font = DEVANAGARI_FONT_NAME if hindi else HEADLINE_FONT_NAME
    scale = (DEVANAGARI_SIZE_SCALE if hindi else 1.0) * scale_res
    caption_size = round(spec.font_size * scale)
    headline_size = round(HEADLINE_FONT_SIZE * scale)

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {play_res_x}",
        f"PlayResY: {play_res_y}",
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
            f"Style: Default,{caption_font},{caption_size},{spec.primary_color},"
            f"{active_color},{spec.outline_color},{spec.back_color},"
            f"{spec.bold},0,0,0,100,100,0,0,{spec.border_style},{spec.outline},"
            f"{spec.shadow},{alignment},{CAPTION_SAFE_MARGIN_X},"
            f"{CAPTION_SAFE_MARGIN_X},{margin_v},1"
        ),
    ]
    if include_headline:
        lines.append(
            f"Style: Headline,{headline_font},{headline_size},"
            f"{ASS_WHITE},{ASS_WHITE},{ASS_BLACK},&H80000000&,"
            f"0,0,0,0,100,100,0,0,1,{HEADLINE_OUTLINE},{HEADLINE_SHADOW},"
            f"8,{CAPTION_SAFE_MARGIN_X},{CAPTION_SAFE_MARGIN_X},"
            f"{headline_margin_top},1"
        )
    lines.extend(
        [
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    if include_headline:
        headline_ass = r"\N".join(headline_lines)
        lines.append(
            f"Dialogue: 1,0:00:00.00,{format_ass_time(clip_duration)},"
            f"Headline,,0,0,0,,{headline_ass}"
        )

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

            parts = []
            for pos, tok in enumerate(safe_tokens):
                word_i = group.words[pos].i
                if pos == idx:
                    parts.append(f"{{\\c{active_color}}}{tok}{{\\r}}")
                elif highlight_word_indices and word_i in highlight_word_indices:
                    parts.append(f"{{\\c{ASS_LIME}}}{tok}{{\\r}}")
                else:
                    parts.append(tok)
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
    caption_position: CaptionPosition = "lower",
    headline: str | None = None,
    highlight_color: str | None = None,
    highlight_word_indices: set[int] | None = None,
    play_res_x: int = PLAY_RES_X,
    play_res_y: int = PLAY_RES_Y,
) -> Path:
    """Atomically write ASS captions for `[clip_start, clip_end]` starting at zero."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    content = build_ass_content(
        words,
        clip_start,
        clip_end,
        style=style,
        caption_position=caption_position,
        headline=headline,
        highlight_color=highlight_color,
        highlight_word_indices=highlight_word_indices,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
    )
    try:
        tmp_path.write_text(content, encoding="utf-8-sig")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path


def format_srt_time(seconds: float) -> str:
    """Format seconds as SRT timestamp `HH:MM:SS,mmm` (clamped >= 0)."""
    total_ms = max(0, round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_srt_content(
    words: Sequence[Word],
    clip_start: float,
    clip_end: float,
) -> str:
    """Build plain SRT subtitles with cue times starting at zero for the clip."""
    clip_words = [
        w for w in words if w.end > clip_start and w.start < clip_end
    ]
    groups = group_caption_words(clip_words)
    if not groups:
        return ""

    blocks: list[str] = []
    for index, group in enumerate(groups, start=1):
        rel_start = max(0.0, group.start - clip_start)
        rel_end = max(rel_start + 0.01, group.end - clip_start)
        if clip_end > clip_start:
            rel_end = min(rel_end, max(rel_start + 0.01, clip_end - clip_start))
        plain_text = " ".join(
            " ".join(w.text.replace("\r", " ").replace("\n", " ").split())
            for w in group.words
        )
        blocks.append(
            f"{index}\n{format_srt_time(rel_start)} --> {format_srt_time(rel_end)}\n{plain_text}"
        )

    return "\n\n".join(blocks) + "\n"


def write_srt_captions(
    words: Sequence[Word],
    clip_start: float,
    clip_end: float,
    output_path: Path,
) -> Path:
    """Atomically write plain UTF-8 SRT subtitles for `[clip_start, clip_end]`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f"{output_path.stem}.tmp{output_path.suffix}")
    content = build_srt_content(words, clip_start, clip_end)
    try:
        tmp_path.write_text(content, encoding="utf-8", newline="\n")
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path
