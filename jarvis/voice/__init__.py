"""Voice pipeline modules for Jarvis."""

from jarvis.voice.tts import (
    RECOMMENDED_EDGE_VOICES,
    RECOMMENDED_OPENAI_VOICES,
    SynthesizedAudio,
    VoiceSynthesizer,
)
from jarvis.voice.wake_word import LocalWakeWordListener, strip_wake_word

__all__ = [
    "VoiceSynthesizer",
    "SynthesizedAudio",
    "RECOMMENDED_EDGE_VOICES",
    "RECOMMENDED_OPENAI_VOICES",
    "LocalWakeWordListener",
    "strip_wake_word",
]
