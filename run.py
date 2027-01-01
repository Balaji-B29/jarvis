"""One-command launcher for Jarvis Voice Assistant."""

from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

from jarvis.config import load_settings


def _open_browser_soon(url: str, delay: float = 1.1) -> None:
    def _runner() -> None:
        time.sleep(delay)
        webbrowser.open(url)

    threading.Thread(target=_runner, daemon=True).start()


def main() -> None:
    settings = load_settings()
    url = f"http://{settings.host}:{settings.port}"
    print("=" * 60)
    print("  JARVIS Voice Assistant")
    print(f"  Orb UI:    {url}")
    print(f"  Wake word: '{settings.wake_word}'")
    print(f"  Provider:  {settings.provider} (TTS: {settings.tts_provider})")
    print("  Press Ctrl+C to stop.")
    print("=" * 60)

    if settings.open_browser:
        _open_browser_soon(url)

    uvicorn.run(
        "jarvis.server:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
