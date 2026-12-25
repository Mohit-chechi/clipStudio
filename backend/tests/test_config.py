from __future__ import annotations

from pathlib import Path

import pytest

from app.config import SettingsError, load_settings

ENV_KEYS = (
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OLLAMA_MODEL",
    "WHISPER_MODEL",
    "WHISPER_DEVICE",
    "WHISPER_COMPUTE_TYPE",
    "ALLOW_YOUTUBE_LINKS",
    "SESSION_SECRET",
    "TOKEN_KEY",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
)


@pytest.fixture(autouse=True)
def clear_env_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_loads_defaults_without_env_file(tmp_path: Path) -> None:
    missing_env = tmp_path / ".env"
    cfg = load_settings(env_file=missing_env)

    assert cfg.llm_provider == "gemini"
    assert cfg.whisper_device == "cpu"
    assert cfg.whisper_model == "small.en"
    assert cfg.whisper_compute_type == "int8"
    assert cfg.allow_youtube_links is True
    assert cfg.gemini_api_key == ""


def test_reads_values_from_env_file(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "LLM_PROVIDER=ollama\n"
        "OLLAMA_MODEL=gemma3:4b\n"
        "ALLOW_YOUTUBE_LINKS=false\n"
        "WHISPER_MODEL=large-v3-turbo\n",
        encoding="utf-8",
    )

    cfg = load_settings(env_file=env_path)
    assert cfg.llm_provider == "ollama"
    assert cfg.ollama_model == "gemma3:4b"
    assert cfg.allow_youtube_links is False
    assert cfg.whisper_model == "large-v3-turbo"


def test_require_for_gemini_lists_missing_keys(tmp_path: Path) -> None:
    cfg = load_settings(env_file=tmp_path / ".env")

    with pytest.raises(SettingsError) as exc_info:
        cfg.require_for("gemini")

    msg = str(exc_info.value)
    assert "GEMINI_API_KEY" in msg
    assert "GEMINI_MODEL" in msg
    assert "Milestone 4" in msg


def test_require_for_gemini_passes_when_set(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text(
        "GEMINI_API_KEY=test-key\nGEMINI_MODEL=gemini-flash-lite\n",
        encoding="utf-8",
    )
    cfg = load_settings(env_file=env_path)
    cfg.require_for("gemini")


def test_whitespace_only_value_counts_as_missing(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("SESSION_SECRET=   \n", encoding="utf-8")
    cfg = load_settings(env_file=env_path)

    with pytest.raises(SettingsError) as exc_info:
        cfg.require_for("auth")

    assert "SESSION_SECRET" in str(exc_info.value)


def test_require_for_youtube_oauth_lists_all_missing_keys(tmp_path: Path) -> None:
    cfg = load_settings(env_file=tmp_path / ".env")

    with pytest.raises(SettingsError) as exc_info:
        cfg.require_for("youtube_oauth")

    msg = str(exc_info.value)
    assert "TOKEN_KEY" in msg
    assert "GOOGLE_CLIENT_ID" in msg
    assert "GOOGLE_CLIENT_SECRET" in msg
    assert "Milestone 13" in msg


def test_invalid_setting_raises_clear_error(tmp_path: Path) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("LLM_PROVIDER=banana\n", encoding="utf-8")

    with pytest.raises(SettingsError) as exc_info:
        load_settings(env_file=env_path)

    assert "LLM_PROVIDER" in str(exc_info.value)
