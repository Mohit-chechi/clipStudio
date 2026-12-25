from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Any

from google import genai
from google.genai import types

from app.config import settings
from app.pipeline.transcribe import Sentence
from app.providers.llm_base import (
    ClipProposalList,
    ProposedClip,
    build_selection_prompt,
    call_with_retries,
)


class GeminiClipProvider:
    """Gemini clip-selection provider using structured JSON output (`google-genai`)."""

    name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client
        self._sleep = sleep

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

    def _send(self, client: Any, model: str, prompt: str) -> str:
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
        return getattr(response, "text", None) or ""

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        api_key, model = self._resolve_credentials()
        client = self._get_client(api_key)
        base_prompt = build_selection_prompt(sentences, count, length)
        valid_ids = {s.id for s in sentences}
        return call_with_retries(
            lambda prompt: self._send(client, model, prompt),
            base_prompt,
            valid_ids,
            sleep=self._sleep,
        )
