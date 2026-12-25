from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from google import genai
from google.genai import types
from pydantic import ValidationError

from app.config import settings
from app.pipeline.transcribe import Sentence
from app.providers.llm_base import ClipProposalList, LLMProviderError, ProposedClip


def _format_basic_transcript(
    sentences: Sequence[Sentence],
    count: int,
    length: tuple[int, int],
) -> str:
    min_s, max_s = length
    lines = [f"[{s.id}] ({s.start:.1f}s) {s.text}" for s in sentences]
    header = (
        f"Pick up to {count} standalone clip moments lasting {min_s} to {max_s} seconds.\n"
        "Use only sentence numbers from this list:\n"
    )
    return header + "\n".join(lines)


class GeminiClipProvider:
    """Gemini clip-selection provider using structured JSON output (`google-genai`)."""

    name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client

    def _resolve_credentials(self) -> tuple[str, str]:
        api_key = self._api_key if self._api_key is not None else settings.gemini_api_key
        model = self._model if self._model is not None else settings.gemini_model
        if not api_key.strip() or not model.strip():
            settings.require_for("gemini")
        return api_key.strip(), model.strip()

    def _get_client(self, api_key: str) -> Any:
        if self._client is not None:
            return self._client
        return genai.Client(api_key=api_key)

    def generate_structured(self, prompt: str) -> ClipProposalList:
        """Send `prompt` to the model from `.env` and parse a structured `ClipProposalList`."""
        api_key, model = self._resolve_credentials()
        client = self._get_client(api_key)
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ClipProposalList,
            temperature=0.2,
        )
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )
        raw_text = getattr(response, "text", None) or ""
        try:
            return ClipProposalList.model_validate_json(raw_text)
        except ValidationError as exc:
            raise LLMProviderError(
                "invalid_llm_json",
                "The AI returned an unexpected response format. Please try again.",
            ) from exc

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        prompt = _format_basic_transcript(sentences, count, length)
        return self.generate_structured(prompt).clips
