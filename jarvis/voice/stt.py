"""Optional server-side Speech-to-Text helper (OpenAI Whisper API or local faster-whisper)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import httpx

from jarvis.config import Settings


async def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str,
    settings: Settings,
) -> str:
    """Transcribe audio bytes via OpenAI Whisper API or local faster-whisper if installed."""
    if not audio_bytes:
        return ""

    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    files={"file": (filename or "speech.webm", audio_bytes)},
                    data={"model": "whisper-1"},
                )
                resp.raise_for_status()
                return (resp.json().get("text") or "").strip()
        except Exception:  # noqa: BLE001
            pass

    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError:
        return ""

    suffix = Path(filename or "speech.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(audio_bytes)
        tmp.flush()
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(tmp.name, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments).strip()
