from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import SettingsError
from app.pipeline.transcribe import Sentence
from app.providers.gemini import GeminiClipProvider
from app.providers.llm_base import (
    LENGTH_CHOICES,
    FakeClipProvider,
    LLMProviderError,
    ProposedClip,
    get_clip_provider,
)
from app.providers.ollama import OllamaClipProvider


def _sample_sentences() -> list[Sentence]:
    return [
        Sentence(id=0, start=0.0, end=5.0, text="Why do most plans fail?", start_word_i=0, end_word_i=4),
        Sentence(id=1, start=5.2, end=35.0, text="Because they skip small tests.", start_word_i=5, end_word_i=9),
    ]


def _sample_clip(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "start_sentence": 0,
        "end_sentence": 1,
        "headline": "Why most plans fail",
        "reason": "Opens with a sharp question and resolves cleanly.",
        "description": "A short tip on testing small steps early.",
        "hashtags": ["#coding", "#learning", "#projects"],
        "hook": 85,
        "engagement": 78,
    }
    data.update(overrides)
    return data


def test_proposed_clip_validation() -> None:
    clip = ProposedClip.model_validate(_sample_clip())
    assert clip.headline == "Why most plans fail"
    assert clip.hook == 85

    with pytest.raises(ValidationError):
        ProposedClip.model_validate(_sample_clip(headline="x" * 46))
    with pytest.raises(ValidationError):
        ProposedClip.model_validate(_sample_clip(hook=101))
    with pytest.raises(ValidationError):
        ProposedClip.model_validate(_sample_clip(engagement=-1))
    with pytest.raises(ValidationError):
        ProposedClip.model_validate(_sample_clip(hashtags=["#one", "#two"]))


def test_fake_clip_provider_matches_interface() -> None:
    clip = ProposedClip.model_validate(_sample_clip())
    provider = FakeClipProvider(clips=[clip])

    result = provider.propose_clips(_sample_sentences(), count=5, length=LENGTH_CHOICES["medium"])

    assert result == [clip]
    assert provider.name == "fake"
    assert len(provider.calls) == 1
    assert provider.calls[0][1] == 5
    assert provider.calls[0][2] == (30, 60)


def test_get_clip_provider_selects_configured_provider() -> None:
    assert isinstance(get_clip_provider("gemini"), GeminiClipProvider)
    assert isinstance(get_clip_provider("ollama"), OllamaClipProvider)

    with pytest.raises(LLMProviderError) as exc_info:
        get_clip_provider("unknown")
    assert exc_info.value.code == "unknown_provider"


def test_real_providers_validate_settings_and_do_not_fake_results() -> None:
    sents = _sample_sentences()

    with pytest.raises(SettingsError):
        GeminiClipProvider().propose_clips(sents, 3, (30, 60))

    with pytest.raises(LLMProviderError) as exc_info:
        GeminiClipProvider(api_key="k", model="m").propose_clips(sents, 3, (30, 60))
    assert exc_info.value.code == "gemini_not_wired"

    with pytest.raises(SettingsError):
        OllamaClipProvider().propose_clips(sents, 3, (30, 60))

    with pytest.raises(LLMProviderError) as exc_info:
        OllamaClipProvider(model="m").propose_clips(sents, 3, (30, 60))
    assert exc_info.value.code == "ollama_not_wired"
