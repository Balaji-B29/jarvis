"""End-to-end tests for JarvisAssistant orchestration and confirmation flow."""

from __future__ import annotations

from pathlib import Path

from jarvis.assistant import JarvisAssistant
from jarvis.config import Settings
from jarvis.storage import Storage
from jarvis.tools import build_tool_registry
from jarvis.tools.productivity_tools import TimerManager
from jarvis.voice.tts import VoiceSynthesizer


def _make_assistant(tmp_path: Path) -> JarvisAssistant:
    settings = Settings(
        provider="fallback",
        tts_provider="browser",
        data_dir=tmp_path,
        screenshot_dir=tmp_path / "shots",
    )
    storage = Storage(tmp_path / "jarvis.db")
    timers = TimerManager()
    registry = build_tool_registry(settings, storage, timers)
    synth = VoiceSynthesizer(settings)
    return JarvisAssistant(settings, storage, registry, timers, synth)


async def test_assistant_executes_calculation(tmp_path: Path):
    assistant = _make_assistant(tmp_path)
    turn = await assistant.process_text("What is 15 * 4?", with_audio=False)
    assert turn.provider == "fallback"
    assert "60" in turn.reply
    assert len(turn.actions) == 1
    assert turn.actions[0]["name"] == "calculate"


async def test_assistant_confirmation_cancel_flow(tmp_path: Path):
    assistant = _make_assistant(tmp_path)
    turn1 = await assistant.process_text("Lock my computer", with_audio=False)
    assert turn1.pending_confirmation is not None

    turn2 = await assistant.process_text("no", with_audio=False)
    assert "canceled" in turn2.reply.lower()
    assert turn2.pending_confirmation is None
