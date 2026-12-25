from __future__ import annotations

from pathlib import Path

import pytest

from app.pipeline.captions import (
    ASS_CYAN,
    ASS_YELLOW,
    CAPTION_STYLES,
    CaptionGroup,
    build_ass_content,
    format_ass_time,
    group_caption_words,
    write_ass_captions,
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

    assert set(CAPTION_STYLES.keys()) == {"bold_pop", "boxed", "clean"}
    with pytest.raises(ValueError, match="Unknown caption style"):
        build_ass_content(words, 0.0, 1.0, style="neon")  # type: ignore[arg-type]
