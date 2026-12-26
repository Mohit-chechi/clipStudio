from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"
DATA_DIR = PROJECT_ROOT / "data"
VIDEOS_DIR = DATA_DIR / "videos"

FeatureName = Literal["gemini", "ollama", "auth", "youtube_oauth"]

_FEATURE_REQUIREMENTS: dict[FeatureName, tuple[tuple[str, ...], str]] = {
    "gemini": (
        ("gemini_api_key", "gemini_model"),
        "clip selection with Gemini (Milestone 4)",
    ),
    "ollama": (
        ("ollama_model",),
        "clip selection with Ollama (Milestone 4)",
    ),
    "auth": (
        ("session_secret",),
        "user sign-in sessions (Milestone 7)",
    ),
    "youtube_oauth": (
        ("token_key", "google_client_id", "google_client_secret"),
        "connecting and publishing to YouTube (Milestone 13)",
    ),
}


class SettingsError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    llm_provider: Literal["gemini", "ollama"] = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = ""
    ollama_model: str = ""

    whisper_model: str = "small.en"
    whisper_model_multi: str = "small"  # used for Hindi and Auto
    whisper_device: Literal["cuda", "cpu"] = "cpu"
    whisper_compute_type: str = "int8"

    allow_youtube_links: bool = True

    session_secret: str = ""
    token_key: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""

    def require_keys(self, *field_names: str, reason: str = "") -> None:
        """Stop with a clear message if any listed setting is blank."""
        missing: list[str] = []
        for name in field_names:
            value = getattr(self, name, None)
            if value is None or (isinstance(value, str) and not value.strip()):
                missing.append(name.upper())

        if missing:
            keys_text = ", ".join(missing)
            purpose = f" for {reason}" if reason else ""
            raise SettingsError(
                f"Missing required setting(s){purpose}: {keys_text}. "
                f"Copy .env.example to .env at {ENV_FILE} and fill them in."
            )

    def require_for(self, feature: FeatureName) -> None:
        """Validate only the keys needed by a specific feature/milestone."""
        keys, reason = _FEATURE_REQUIREMENTS[feature]
        self.require_keys(*keys, reason=reason)


def load_settings(env_file: Path | None = ENV_FILE) -> Settings:
    """Load settings from `.env` (if present) and environment variables."""
    try:
        return Settings(_env_file=env_file)
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            key = loc.upper() if loc else "UNKNOWN_SETTING"
            msg = err.get("msg", "invalid value")
            problems.append(f"{key} ({msg})")
        details = "; ".join(problems)
        raise SettingsError(
            f"Invalid setting(s) in {env_file or 'environment'}: {details}. "
            "Check .env.example for the allowed values."
        ) from exc


settings = load_settings()
