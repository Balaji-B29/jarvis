"""Configuration management for Jarvis."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCREENSHOT_DIR = DATA_DIR / "screenshots"


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    """Runtime settings loaded from environment variables and `.env`."""

    provider: str = "auto"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_tts_model: str = "tts-1"
    openai_tts_voice: str = "nova"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"

    tts_provider: str = "edge"
    edge_voice: str = "en-US-AvaNeural"
    tts_rate: str = "+0%"

    wake_word: str = "jarvis"
    local_mic: bool = False
    picovoice_access_key: str = ""

    user_name: str = ""
    default_city: str = ""

    host: str = "127.0.0.1"
    port: int = 8765
    open_browser: bool = True

    data_dir: Path = field(default_factory=lambda: DATA_DIR)
    screenshot_dir: Path = field(default_factory=lambda: SCREENSHOT_DIR)

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    def public_dict(self) -> dict[str, Any]:
        """Return safe settings suitable for sending to the Web UI (no API keys)."""
        return {
            "provider": self.provider,
            "openai_configured": bool(self.openai_api_key),
            "openai_model": self.openai_model,
            "openai_tts_voice": self.openai_tts_voice,
            "gemini_configured": bool(self.gemini_api_key),
            "gemini_model": self.gemini_model,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "tts_provider": self.tts_provider,
            "edge_voice": self.edge_voice,
            "tts_rate": self.tts_rate,
            "wake_word": self.wake_word,
            "local_mic": self.local_mic,
            "user_name": self.user_name,
            "default_city": self.default_city,
        }

    def apply_overrides(self, updates: dict[str, Any]) -> None:
        """Apply safe runtime overrides from the UI settings drawer."""
        allowed = {
            "provider",
            "openai_model",
            "openai_tts_voice",
            "gemini_model",
            "ollama_base_url",
            "ollama_model",
            "tts_provider",
            "edge_voice",
            "tts_rate",
            "wake_word",
            "user_name",
            "default_city",
        }
        for key, value in updates.items():
            if key in allowed and isinstance(value, str):
                cleaned = value.strip()
                if key == "wake_word":
                    cleaned = cleaned.lower() or "jarvis"
                elif key == "provider":
                    cleaned = cleaned.lower()
                    if cleaned not in {"auto", "openai", "gemini", "ollama", "fallback"}:
                        continue
                elif key == "tts_provider":
                    cleaned = cleaned.lower()
                    if cleaned not in {"edge", "openai", "browser"}:
                        continue
                setattr(self, key, cleaned)


def load_settings(env_path: Path | None = None) -> Settings:
    """Load settings from `.env` and environment variables."""
    target = env_path or (BASE_DIR / ".env")
    if target.exists():
        load_dotenv(target, override=False)

    settings = Settings(
        provider=os.getenv("JARVIS_PROVIDER", "auto").strip().lower(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        openai_tts_model=os.getenv("OPENAI_TTS_MODEL", "tts-1").strip(),
        openai_tts_voice=os.getenv("OPENAI_TTS_VOICE", "nova").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2").strip(),
        tts_provider=os.getenv("JARVIS_TTS_PROVIDER", "edge").strip().lower(),
        edge_voice=os.getenv("JARVIS_EDGE_VOICE", "en-US-AvaNeural").strip(),
        tts_rate=os.getenv("JARVIS_TTS_RATE", "+0%").strip(),
        wake_word=os.getenv("JARVIS_WAKE_WORD", "jarvis").strip().lower() or "jarvis",
        local_mic=_as_bool(os.getenv("JARVIS_LOCAL_MIC"), False),
        picovoice_access_key=os.getenv("PICOVOICE_ACCESS_KEY", "").strip(),
        user_name=os.getenv("JARVIS_USER_NAME", "").strip(),
        default_city=os.getenv("JARVIS_DEFAULT_CITY", "").strip(),
        host=os.getenv("JARVIS_HOST", "127.0.0.1").strip(),
        port=int(os.getenv("JARVIS_PORT", "8765")),
        open_browser=_as_bool(os.getenv("JARVIS_OPEN_BROWSER"), True),
    )
    settings.ensure_dirs()
    return settings
