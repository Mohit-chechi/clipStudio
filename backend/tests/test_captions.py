from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.captions import (
    ASS_CYAN,
    ASS_YELLOW,
    CAPTION_STYLES,
    CaptionGroup,
    build_ass_content,
    build_srt_content,
    format_ass_time,
    format_srt_time,
    group_caption_words,
    wrap_headline,
    write_ass_captions,
    write_srt_captions,
)
from app.pipeline.transcribe import Word


def _w(i: int, start: float, end: float, text: str) -> Word:
    return Word(i=i, start=start, end=end, text=text, probability=0.95)


def test_group_caption_words_empty_and_4_word_cap() -> None:
    assert group_caption_words([]) == []

    words = [_w(i, i * 0.3, i * 0.3 + 0.2, "hi") for i in range(6)]
    groups = group_caption_words(words)
    assert [g.text for g in groups] == ["hi hi hi hi", "hi hi"]
    assert isinstance(groups[0], CaptionGroup)
    assert len(groups[0].words) == 4


def test_group_caption_words_20_char_cap_and_long_word() -> None:
    # "1234567890 123456789" is exactly 20 chars -> stays together
    exact = [_w(0, 0.0, 0.3, "1234567890"), _w(1, 0.3, 0.6, "123456789")]
    assert [g.text for g in group_caption_words(exact)] == ["1234567890 123456789"]

    # Adding 1 more char (21) -> breaks
    over = [_w(0, 0.0, 0.3, "1234567890"), _w(1, 0.3, 0.6, "1234567890")]
    assert [g.text for g in group_caption_words(over)] == ["1234567890", "1234567890"]

    # Single word > 20 chars stays intact as its own group
    long_word = [_w(0, 0.0, 0.8, "supercalifragilisticexpialidocious"), _w(1, 0.8, 1.0, "ok")]
    assert [g.text for g in group_caption_words(long_word)] == [
        "supercalifragilisticexpialidocious",
        "ok",
    ]


def test_group_caption_words_punctuation_and_pause_boundaries() -> None:
    words = [
        _w(0, 0.0, 0.3, "Wait,"),
        _w(1, 0.3, 0.6, "stop"),
        _w(2, 1.1, 1.4, "now"),    # exact 0.5s pause (1.1 - 0.6) -> stays together
        _w(3, 1.91, 2.2, "then"),  # 0.51s pause -> splits
        _w(4, 2.2, 2.5, 'go!"'),   # punctuation inside quote -> splits after
        _w(5, 2.5, 2.8, "Yes"),
    ]
    assert [g.text for g in group_caption_words(words)] == [
        "Wait,",
        "stop now",
        'then go!"',
        "Yes",
    ]


def test_format_ass_time_rollover_and_clamping() -> None:
    assert format_ass_time(-1.0) == "0:00:00.00"
    assert format_ass_time(0.0) == "0:00:00.00"
    assert format_ass_time(59.999) == "0:01:00.00"
    assert format_ass_time(3661.25) == "1:01:01.25"


def test_build_and_write_ass_captions_relative_to_zero(tmp_path: Path) -> None:
    words = [
        _w(0, 10.0, 10.3, "Before"),
        _w(1, 30.2, 30.5, "Watch"),
        _w(2, 30.55, 30.9, "this"),
        _w(3, 30.9, 31.3, "{trick}!"),
        _w(4, 40.0, 40.4, "After"),
    ]

    content = build_ass_content(words, clip_start=30.0, clip_end=35.0)
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "Montserrat ExtraBold" in content

    dialogues = [line for line in content.splitlines() if line.startswith("Dialogue:")]
    assert len(dialogues) == 3  # exactly 1 line per spoken word inside [30, 35]
    assert "0:00:00.20," in dialogues[0]
    assert f"{{\\c{ASS_YELLOW}}}Watch{{\\r}} this (trick)!" in dialogues[0]
    assert f"Watch {{\\c{ASS_YELLOW}}}this{{\\r}} (trick)!" in dialogues[1]
    assert f"Watch this {{\\c{ASS_YELLOW}}}(trick)!{{\\r}}" in dialogues[2]

    out = write_ass_captions(words, 30.0, 35.0, tmp_path / "captions.ass")
    assert out.exists()
    assert not (tmp_path / "captions.tmp.ass").exists()


def test_three_caption_styles_bold_pop_boxed_clean() -> None:
    words = [_w(0, 0.2, 0.6, "Hello")]

    bold_pop = build_ass_content(words, 0.0, 1.0, style="bold_pop")
    assert "Montserrat ExtraBold,76" in bold_pop
    assert ",1,7,2,2,90,90,420,1" in bold_pop
    assert ASS_YELLOW in bold_pop

    boxed = build_ass_content(words, 0.0, 1.0, style="boxed")
    assert "Inter,62" in boxed
    assert ",3,16,0,2,90,90,420,1" in boxed  # BorderStyle=3 dark box

    clean = build_ass_content(words, 0.0, 1.0, style="clean")
    assert "Inter SemiBold,54" in clean
    assert ",1,3,1,2,90,90,420,1" in clean  # thinner outline
    assert ASS_CYAN in clean

    assert set(CAPTION_STYLES.keys()) == {"bold_pop", "boxed", "clean", "neon_lime", "minimal"}
    with pytest.raises(ValueError, match="Unknown caption style"):
        build_ass_content(words, 0.0, 1.0, style="neon")  # type: ignore[arg-type]


def test_safe_area_positions_and_headline_max_two_lines(tmp_path: Path) -> None:
    words = [_w(0, 10.2, 10.6, "Hello")]

    # Lower safe area (default): bottom-center, 90px sides, 420px bottom.
    lower = build_ass_content(words, 10.0, 15.0, headline="  ")
    assert ",2,90,90,420,1" in lower
    assert "Style: Headline," not in lower

    # Middle position: middle-center, 90px sides, 0 vertical margin.
    middle = build_ass_content(words, 10.0, 15.0, caption_position="middle")
    assert ",5,90,90,0,1" in middle

    with pytest.raises(ValueError, match="Unknown caption position"):
        build_ass_content(words, 0.0, 1.0, caption_position="top")  # type: ignore[arg-type]

    # Headline wrapping & escaping (at most 2 lines).
    assert wrap_headline("   ") == []
    assert wrap_headline("Short hook") == ["Short hook"]
    two_lines = wrap_headline("Why most people quit way too early")
    assert len(two_lines) == 2
    assert all(len(line) <= 24 for line in two_lines)

    long_lines = wrap_headline(
        "This headline is definitely far too long to fit cleanly inside two short lines"
    )
    assert len(long_lines) == 2
    assert long_lines[1].endswith("...")
    assert all(len(line) <= 24 for line in long_lines)

    escaped = wrap_headline("Line1\n{trick} \\ win")
    assert escaped == ["Line1 (trick) / win"]

    out_path = tmp_path / "headline.ass"
    write_ass_captions(
        words,
        10.0,
        15.0,
        out_path,
        caption_position="middle",
        headline="Why most people quit way too early",
    )
    content = out_path.read_text(encoding="utf-8-sig")
    assert ",5,90,90,0,1" in content
    assert "Style: Headline,Montserrat ExtraBold,58," in content
    assert ",8,90,90,220,1" in content
    headline_lines = [
        line for line in content.splitlines() if line.startswith("Dialogue: 1,")
    ]
    assert len(headline_lines) == 1
    assert "0:00:00.00,0:00:05.00,Headline,,0,0,0,," in headline_lines[0]
    assert r"\N" in headline_lines[0]
    assert headline_lines[0].count(r"\N") == 1


def test_format_build_and_write_srt_captions(tmp_path: Path) -> None:
    assert format_srt_time(-1.0) == "00:00:00,000"
    assert format_srt_time(0.0) == "00:00:00,000"
    assert format_srt_time(59.9999) == "00:01:00,000"
    assert format_srt_time(3661.234) == "01:01:01,234"

    assert build_srt_content([], 0.0, 5.0) == ""

    words = [
        _w(0, 5.0, 5.3, "Before"),
        _w(1, 10.2, 10.5, "Watch"),
        _w(2, 10.5, 10.9, "this!"),
        _w(3, 11.1, 11.6, "Line\nbreak"),
        _w(4, 20.0, 20.4, "After"),
    ]
    srt = build_srt_content(words, 10.0, 15.0)
    assert srt == (
        "1\n00:00:00,200 --> 00:00:00,900\nWatch this!\n\n"
        "2\n00:00:01,100 --> 00:00:01,600\nLine break\n"
    )
    assert "{\\" not in srt

    out = write_srt_captions(words, 10.0, 15.0, tmp_path / "captions.srt")
    assert out.exists()
    assert not (tmp_path / "captions.tmp.srt").exists()
    assert out.read_bytes() == srt.encode("utf-8")
