from pathlib import Path

from PIL import Image

from app.api.videos import safe_filename_slug
from app.pipeline.captions import write_ass_captions
from app.pipeline.text import has_devanagari
from app.pipeline.thumbnail import render_thumbnail
from app.pipeline.transcribe import Word, build_sentences


def _words(texts: list[str]) -> list[Word]:
    return [
        Word(i=i, start=i * 0.4, end=i * 0.4 + 0.35, text=t, probability=0.9)
        for i, t in enumerate(texts)
    ]


def test_hindi_full_stop_ends_a_sentence() -> None:
    assert len(build_sentences(_words(["यह", "ठीक", "है।", "अब", "चलें"]))) == 2
    assert has_devanagari("नमस्ते") and not has_devanagari("hello")


def test_hindi_captions_use_hindi_font(tmp_path: Path) -> None:
    out = tmp_path / "c.ass"
    write_ass_captions(
        _words(["ज़िंदगी", "में"]),
        0.0,
        1.0,
        out,
        style="bold_pop",
        caption_position="lower",
        headline="अनुशासन",
    )
    text = out.read_text(encoding="utf-8")
    assert "Poppins ExtraBold" in text and "Montserrat" not in text


def test_hindi_thumbnail_is_created(tmp_path: Path) -> None:
    frame = tmp_path / "f.jpg"
    Image.new("RGB", (1080, 1920), (40, 60, 90)).save(frame)
    out = render_thumbnail(frame, tmp_path / "t.jpg", line1="ज़िंदगी में", line2="अनुशासन क्यों?")
    with Image.open(out) as img:
        assert img.size == (1080, 1920)


def test_file_names_keep_hindi() -> None:
    assert safe_filename_slug("ज़िंदगी का सच!") == "ज़िंदगी-का-सच"
    assert safe_filename_slug("../../etc") == "etc"
