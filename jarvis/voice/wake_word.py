"""Wake word detection utilities and optional local microphone listener.

The Web Orb UI already provides continuous hands-free 'Jarvis' wake-word detection
using the browser SpeechRecognition API with zero extra C-library setup.

This module adds an optional server-side desktop microphone wake-word loop using
`openwakeword` (free local `hey_jarvis` ONNX model) or `pvporcupine` when installed.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Awaitable, Callable

from jarvis.config import Settings

logger = logging.getLogger(__name__)

WakeCallback = Callable[[str], Awaitable[None]]

# Common speech-to-text variants of "Jarvis"
_WAKE_VARIANTS = ("jarvis", "jervis", "jarvus", "jarviss", "jarvys")


def strip_wake_word(transcript: str, wake_word: str = "jarvis") -> tuple[bool, str]:
    """Detect whether `transcript` contains the wake word and return the remaining command."""
    raw = transcript.strip()
    if not raw:
        return False, ""

    variants = list(_WAKE_VARIANTS)
    custom = wake_word.strip().lower()
    if custom and custom not in variants:
        variants.insert(0, custom)

    escaped = "|".join(re.escape(v) for v in variants)
    pattern = re.compile(
        rf"^(?:hey|hi|ok|okay|yo|hello)?[\s,]*(?:{escaped})[\s,.:!?]*(.*)$",
        re.IGNORECASE,
    )
    match = pattern.match(raw)
    if match:
        return True, match.group(1).strip()

    # Also allow mid-sentence wake trigger (e.g., "umm hey jarvis what time is it")
    inline = re.compile(rf"\b(?:hey|ok|okay)?\s*(?:{escaped})\b[\s,.:!?]*(.*)$", re.IGNORECASE)
    inline_match = inline.search(raw)
    if inline_match:
        return True, inline_match.group(1).strip()

    return False, raw


class LocalWakeWordListener:
    """Optional background mic wake-word detector (runs only when JARVIS_LOCAL_MIC=true)."""

    def __init__(self, settings: Settings, on_wake: WakeCallback) -> None:
        self.settings = settings
        self.on_wake = on_wake
        self._stop_event = asyncio.Event()
        self.available = False
        self.engine = "none"

    def detect_engine(self) -> str:
        if self.settings.picovoice_access_key:
            try:
                import pvporcupine  # type: ignore[import-not-found] # noqa: F401
                import sounddevice  # type: ignore[import-not-found] # noqa: F401

                self.engine = "porcupine"
                self.available = True
                return self.engine
            except ImportError:
                pass
        try:
            import numpy  # noqa: F401
            import openwakeword  # type: ignore[import-not-found] # noqa: F401
            import sounddevice  # type: ignore[import-not-found] # noqa: F401

            self.engine = "openwakeword"
            self.available = True
            return self.engine
        except ImportError:
            self.engine = "browser-only"
            self.available = False
            return self.engine

    async def start(self) -> None:
        engine = self.detect_engine()
        if not self.settings.local_mic:
            logger.info("Local mic wake word disabled (using Web Orb wake word).")
            return
        if not self.available:
            logger.warning(
                "Local mic dependencies not installed. Run `pip install -r requirements-voice.txt` "
                "or use the browser wake-word listener."
            )
            return

        logger.info("Starting local wake-word listener using engine: %s", engine)
        loop = asyncio.get_running_loop()
        if engine == "openwakeword":
            await asyncio.to_thread(self._run_openwakeword, loop)
        elif engine == "porcupine":
            await asyncio.to_thread(self._run_porcupine, loop)

    def stop(self) -> None:
        self._stop_event.set()

    def _run_openwakeword(self, loop: asyncio.AbstractEventLoop) -> None:
        import numpy as np
        import sounddevice as sd
        from openwakeword.model import Model  # type: ignore[import-not-found]

        model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        sample_rate = 16000
        block_size = 1280  # 80ms chunks

        with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size) as stream:
            while not self._stop_event.is_set():
                data, _ = stream.read(block_size)
                audio = np.frombuffer(data, dtype=np.int16)
                scores = model.predict(audio)
                for key, score in scores.items():
                    if score >= 0.55:
                        logger.info("Wake word detected (%s: %.2f)", key, score)
                        model.reset()
                        asyncio.run_coroutine_threadsafe(self.on_wake("openwakeword"), loop)
                        break

    def _run_porcupine(self, loop: asyncio.AbstractEventLoop) -> None:
        import pvporcupine  # type: ignore[import-not-found]
        import sounddevice as sd

        porcupine = pvporcupine.create(
            access_key=self.settings.picovoice_access_key,
            keywords=["jarvis"],
        )
        try:
            with sd.InputStream(
                samplerate=porcupine.sample_rate,
                channels=1,
                dtype="int16",
                blocksize=porcupine.frame_length,
            ) as stream:
                while not self._stop_event.is_set():
                    data, _ = stream.read(porcupine.frame_length)
                    pcm = data.flatten().tolist()
                    if porcupine.process(pcm) >= 0:
                        logger.info("Wake word detected (porcupine)")
                        asyncio.run_coroutine_threadsafe(self.on_wake("porcupine"), loop)
        finally:
            porcupine.delete()
