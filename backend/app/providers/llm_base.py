from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from pydantic import BaseModel, Field

from app.config import settings
from app.pipeline.transcribe import Sentence

LENGTH_CHOICES: dict[str, tuple[int, int]] = {
    "short": (20, 40),
    "medium": (30, 60),
    "long": (60, 90),
}


class LLMProviderError(RuntimeError):
    """Error with a safe, plain-English message suitable for showing to the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ProposedClip(BaseModel):
    start_sentence: int = Field(ge=0)
    end_sentence: int = Field(ge=0)
    headline: str = Field(min_length=1, max_length=45)
    reason: str = Field(min_length=1)
    description: str
    hashtags: list[str] = Field(min_length=3, max_length=3)
    hook: int = Field(ge=0, le=100)
    engagement: int = Field(ge=0, le=100)


class ClipProposalList(BaseModel):
    clips: list[ProposedClip] = Field(default_factory=list)


class ClipProvider(Protocol):
    name: str

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]: ...


class FakeClipProvider:
    """Deterministic fake provider for unit tests only."""

    name = "fake"

    def __init__(
        self,
        clips: Sequence[ProposedClip] | None = None,
        handler: Callable[[Sequence[Sentence], int, tuple[int, int]], list[ProposedClip]]
        | None = None,
    ) -> None:
        self._clips = list(clips) if clips is not None else []
        self._handler = handler
        self.calls: list[tuple[list[Sentence], int, tuple[int, int]]] = []

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        sent_list = list(sentences)
        self.calls.append((sent_list, count, length))
        if self._handler is not None:
            return self._handler(sent_list, count, length)
        return list(self._clips[:count])


def get_clip_provider(provider_name: str | None = None) -> ClipProvider:
    """Return the configured real clip-selection provider (`gemini` or `ollama`)."""
    name = (provider_name or settings.llm_provider).strip().lower()
    if name == "gemini":
        from app.providers.gemini import GeminiClipProvider

        return GeminiClipProvider()
    if name == "ollama":
        from app.providers.ollama import OllamaClipProvider

        return OllamaClipProvider()
    raise LLMProviderError(
        "unknown_provider",
        f"Unknown AI provider '{name}'. Use 'gemini' or 'ollama'.",
    )
