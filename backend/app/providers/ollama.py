from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

from app.config import settings
from app.pipeline.transcribe import Sentence
from app.providers.llm_base import (
    ClipProposalList,
    LLMProviderError,
    ProposedClip,
    build_selection_prompt,
    call_with_retries,
)


def _default_post_json(url: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise LLMProviderError(
            "ollama_unreachable",
            "Could not connect to Ollama. Make sure Ollama is running and try again.",
        ) from exc
    except json.JSONDecodeError as exc:
        raise LLMProviderError(
            "invalid_llm_json",
            "Ollama returned an unexpected response format. Please try again.",
        ) from exc


class OllamaClipProvider:
    """Local Ollama backup clip-selection provider using structured JSON outputs."""

    name = "ollama"

    def __init__(
        self,
        model: str | None = None,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 120.0,
        post_json: Callable[[str, dict[str, Any], float], dict[str, Any]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._post_json = post_json or _default_post_json
        self._sleep = sleep

    def _resolve_model(self) -> str:
        model = self._model if self._model is not None else settings.ollama_model
        if not model.strip():
            settings.require_for("ollama")
        return model.strip()

    def _send(self, model: str, prompt: str) -> str:
        url = f"{self._base_url}/api/generate"
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": ClipProposalList.model_json_schema(),
            "options": {"temperature": 0.2},
        }
        data = self._post_json(url, payload, self._timeout)
        return str(data.get("response") or "")

    def propose_clips(
        self,
        sentences: Sequence[Sentence],
        count: int,
        length: tuple[int, int],
    ) -> list[ProposedClip]:
        model = self._resolve_model()
        base_prompt = build_selection_prompt(sentences, count, length)
        valid_ids = {s.id for s in sentences}
        return call_with_retries(
            lambda prompt: self._send(model, prompt),
            base_prompt,
            valid_ids,
            sleep=self._sleep,
        )
