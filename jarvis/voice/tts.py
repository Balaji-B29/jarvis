"""Text-to-speech synthesis: free Sky-like Edge-TTS, OpenAI TTS, and browser fallback."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass

import httpx

from jarvis.config import Settings

try:
    import edge_tts
except ImportError:  # pragma: no cover
    edge_tts = None

RECOMMENDED_EDGE_VOICES = [
    {"id": "en-US-AvaNeural", "label": "Ava (Warm, Sky-like US Female)"},
    {"id": "en-US-EmmaNeural", "label": "Emma (Bright, Friendly US Female)"},
    {"id": "en-US-AndrewNeural", "label": "Andrew (Calm, Natural US Male)"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (Crisp British Female)"},
    {"id": "en-IN-NeerjaNeural", "label": "Neerja (Natural Indian English Female)"},
    {"id": "en-IN-PrabhatNeural", "label": "Prabhat (Natural Indian English Male)"},
]

RECOMMENDED_OPENAI_VOICES = [
    {"id": "nova", "label": "Nova (Warm & Expressive)"},
    {"id": "coral", "label": "Coral (Friendly & Natural)"},
    {"id": "shimmer", "label": "Shimmer (Soft & Clear)"},
    {"id": "sage", "label": "Sage (Calm & Thoughtful)"},
    {"id": "alloy", "label": "Alloy (Balanced & Neutral)"},
    {"id": "echo", "label": "Echo (Smooth & Steady)"},
]


@dataclass
class SynthesizedAudio:
    audio_bytes: bytes
    mime_type: str = "audio/mpeg"
    provider: str = "edge"
    voice: str = ""

    def to_base64(self) -> str:
        return base64.b64encode(self.audio_bytes).decode("ascii")


class VoiceSynthesizer:
    """Synthesizes natural conversational speech with graceful provider fallbacks."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def synthesize(self, text: str) -> SynthesizedAudio | None:
        cleaned = text.strip()
        if not cleaned:
            return None

        # Keep spoken text concise & clean of markdown symbols
        spoken = _strip_markdown_for_speech(cleaned)
        if not spoken:
            return None

        choice = self.settings.tts_provider.lower()
        if choice == "browser":
            return None

        if choice == "openai" and self.settings.openai_api_key:
            result = await self._synthesize_openai(spoken)
            if result:
                return result

        # Default free neural voice via edge-tts
        if edge_tts is not None:
            result = await self._synthesize_edge(spoken)
            if result:
                return result

        return None

    async def _synthesize_edge(self, text: str) -> SynthesizedAudio | None:
        try:
            communicate = edge_tts.Communicate(
                text=text,
                voice=self.settings.edge_voice,
                rate=self.settings.tts_rate,
            )
            buffer = io.BytesIO()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buffer.write(chunk["data"])
            data = buffer.getvalue()
            if data:
                return SynthesizedAudio(
                    audio_bytes=data,
                    mime_type="audio/mpeg",
                    provider="edge",
                    voice=self.settings.edge_voice,
                )
        except Exception:  # noqa: BLE001
            return None
        return None

    async def _synthesize_openai(self, text: str) -> SynthesizedAudio | None:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={
                        "Authorization": f"Bearer {self.settings.openai_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.settings.openai_tts_model,
                        "voice": self.settings.openai_tts_voice,
                        "input": text[:4000],
                        "response_format": "mp3",
                    },
                )
                resp.raise_for_status()
                if resp.content:
                    return SynthesizedAudio(
                        audio_bytes=resp.content,
                        mime_type="audio/mpeg",
                        provider="openai",
                        voice=self.settings.openai_tts_voice,
                    )
        except Exception:  # noqa: BLE001
            return None
        return None


def _strip_markdown_for_speech(text: str) -> str:
    import re

    out = re.sub(r"```.*?```", " ", text, flags=re.S)
    out = re.sub(r"`([^`]+)`", r"\1", out)
    out = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", out)
    out = re.sub(r"[*_~#>]+", " ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out
