from __future__ import annotations

from collections.abc import Sequence

from app.config import settings
from app.pipeline.transcribe import Sentence
from app.providers.llm_base import LLMProviderError, ProposedClip


class GeminiClipProvider:
    """Gemini clip-selection provider (API call wired up in Step 4.3)."""

    name = "gemini"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self._api_key = api_key
        self._model = model

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        if self._api_key is None or self._model is None:
            settings.require_for("gemini")
        raise LLMProviderError(
            "gemini_not_wired",
            "Gemini clip selection will be connected in Step 4.3.",
        )
