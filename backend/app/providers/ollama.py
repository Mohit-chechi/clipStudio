from __future__ import annotations

from collections.abc import Sequence

from app.config import settings
from app.pipeline.transcribe import Sentence
from app.providers.llm_base import LLMProviderError, ProposedClip


class OllamaClipProvider:
    """Local Ollama backup clip-selection provider (wired up in Step 4.9)."""

    name = "ollama"

    def __init__(
        self,
        model: str | None = None,
        base_url: str = "http://127.0.0.1:11434",
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        if self._model is None:
            settings.require_for("ollama")
        raise LLMProviderError(
            "ollama_not_wired",
            "Ollama clip selection will be connected in Step 4.9.",
        )
