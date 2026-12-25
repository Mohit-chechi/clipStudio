from __future__ import annotations

import pytest

from app.pipeline.score import (
    calculate_pause_score,
    calculate_wpm_score,
    score_clip,
)
from app.pipeline.transcribe import Word


def test_wpm_score_boundaries_and_clamping() -> None:
    assert calculate_wpm_score(150, 60.0) == (150.0, 100.0)
    assert calculate_wpm_score(170, 60.0) == (170.0, 100.0)
    assert calculate_wpm_score(190, 60.0) == (190.0, 100.0)
    assert calculate_wpm_score(140, 60.0) == (140.0, 90.0)
    assert calculate_wpm_score(210, 60.0) == (210.0, 80.0)
    assert calculate_wpm_score(10, 60.0) == (10.0, 0.0)
    assert calculate_wpm_score(400, 60.0) == (400.0, 0.0)
    assert calculate_wpm_score(50, 0.0) == (0.0, 0.0)


def test_pause_score_ignores_exact_half_second_and_clamps() -> None:
    words = [
        Word(i=0, start=0.0, end=1.0, text="a", probability=1.0),
        Word(i=1, start=1.5, end=2.0, text="b", probability=1.0),  # exact 0.5s -> ignored
        Word(i=2, start=3.0, end=4.0, text="c", probability=1.0),  # 1.0s pause -> counted
    ]
    pause_s, pause_score = calculate_pause_score(words, 10.0)
    assert pause_s == pytest.approx(1.0)
    assert pause_score == pytest.approx(80.0)  # 100 - 200 * (1 / 10)

    # Huge pause clamps to 0
    huge = [
        Word(i=0, start=0.0, end=0.5, text="a", probability=1.0),
        Word(i=1, start=9.5, end=10.0, text="b", probability=1.0),
    ]
    assert calculate_pause_score(huge, 10.0)[1] == 0.0


def test_score_clip_formula_and_clamping() -> None:
    # 90 words in 30s = 180 WPM -> wpm_score 100, no pauses > 0.5s -> pause_score 100, pacing 100
    words = [
        Word(i=i, start=i * 0.3, end=i * 0.3 + 0.25, text="w", probability=1.0)
        for i in range(90)
    ]
    res = score_clip(words, 0.0, 30.0, hook=80, engagement=60)
    assert res.wpm == 180.0
    assert res.wpm_score == 100.0
    assert res.pause_score == 100.0
    assert res.pacing == 100.0
    # 0.40 * 80 + 0.35 * 100 + 0.25 * 60 = 32 + 35 + 15 = 82
    assert res.score == 82.0

    # Out-of-range AI scores clamp cleanly to 0..100
    clamped = score_clip(words, 0.0, 30.0, hook=150, engagement=-20)
    assert clamped.hook == 100.0
    assert clamped.engagement == 0.0
    assert clamped.score == 75.0  # 40 + 35 + 0
