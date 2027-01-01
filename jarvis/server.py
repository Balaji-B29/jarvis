"""FastAPI + WebSocket server hosting the Jarvis backend and Sky-style Web Orb UI."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from jarvis.assistant import JarvisAssistant
from jarvis.config import Settings, load_settings
from jarvis.providers.factory import resolve_provider
from jarvis.storage import Storage
from jarvis.tools import build_tool_registry
from jarvis.tools.productivity_tools import TimerManager
from jarvis.voice.stt import transcribe_audio_bytes
from jarvis.voice.tts import (
    RECOMMENDED_EDGE_VOICES,
    RECOMMENDED_OPENAI_VOICES,
    VoiceSynthesizer,
)
from jarvis.voice.wake_word import LocalWakeWordListener

WEB_DIR = Path(__file__).resolve().parent / "web"


class ChatRequest(BaseModel):
    text: str
    with_audio: bool = True


class ConfirmRequest(BaseModel):
    id: str = ""
    approved: bool


class NoteRequest(BaseModel):
    title: str = "Quick Note"
    content: str


class ReminderRequest(BaseModel):
    text: str
    when_minutes: int | None = None


class SettingsUpdateRequest(BaseModel):
    updates: dict[str, Any]


class ConnectionManager:
    """Tracks connected Web Orb UI WebSocket clients for live events."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, event: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        payload = json.dumps(event)
        for ws in list(self.clients):
            try:
                await ws.send_text(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    cfg.ensure_dirs()

    storage = Storage(cfg.db_path)
    timer_manager = TimerManager()
    registry = build_tool_registry(cfg, storage, timer_manager)
    synthesizer = VoiceSynthesizer(cfg)
    assistant = JarvisAssistant(cfg, storage, registry, timer_manager, synthesizer)
    connections = ConnectionManager()

    async def _on_timer_complete(payload: dict[str, Any]) -> None:
        audio = await synthesizer.synthesize(payload["message"])
        await connections.broadcast(
            {
                "type": "timer_complete",
                **payload,
                "audio_b64": audio.to_base64() if audio else None,
                "audio_mime": audio.mime_type if audio else "audio/mpeg",
                "tts_provider": audio.provider if audio else "browser",
            }
        )

    timer_manager.set_callback(_on_timer_complete)

    async def _on_local_wake(engine: str) -> None:
        await connections.broadcast({"type": "wake", "engine": engine})

    wake_listener = LocalWakeWordListener(cfg, _on_local_wake)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        wake_task: asyncio.Task[None] | None = None
        if cfg.local_mic:
            wake_task = asyncio.create_task(wake_listener.start())
        try:
            yield
        finally:
            wake_listener.stop()
            timer_manager.cancel()
            if wake_task:
                wake_task.cancel()

    app = FastAPI(title="Jarvis Voice Assistant", version="0.1.0", lifespan=lifespan)

    # Expose internals for testing/extensibility
    app.state.settings = cfg
    app.state.storage = storage
    app.state.registry = registry
    app.state.assistant = assistant
    app.state.timer_manager = timer_manager

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/api/status")
    async def status() -> dict[str, Any]:
        active_provider = await resolve_provider(cfg)
        return {
            "ok": True,
            "active_provider": active_provider.name,
            "settings": cfg.public_dict(),
            "local_wake_engine": wake_listener.detect_engine(),
            "tools_count": len(registry.all_tools()),
            "edge_voices": RECOMMENDED_EDGE_VOICES,
            "openai_voices": RECOMMENDED_OPENAI_VOICES,
        }

    @app.post("/api/settings")
    async def update_settings(body: SettingsUpdateRequest) -> dict[str, Any]:
        cfg.apply_overrides(body.updates)
        active_provider = await resolve_provider(cfg)
        payload = {
            "ok": True,
            "active_provider": active_provider.name,
            "settings": cfg.public_dict(),
        }
        await connections.broadcast({"type": "settings", **payload})
        return payload

    @app.get("/api/tools")
    async def list_tools() -> dict[str, Any]:
        return {"tools": registry.catalog()}

    @app.post("/api/chat")
    async def chat(body: ChatRequest) -> dict[str, Any]:
        result = await assistant.process_text(body.text, with_audio=body.with_audio)
        return result.to_dict()

    @app.post("/api/confirm")
    async def confirm(body: ConfirmRequest) -> dict[str, Any]:
        result = await assistant.handle_confirmation(body.id, body.approved)
        return result.to_dict()

    @app.post("/api/reset")
    async def reset() -> dict[str, Any]:
        assistant.reset_conversation()
        return {"ok": True}

    @app.post("/api/transcribe")
    async def transcribe(file: UploadFile = File(...)) -> dict[str, Any]:
        data = await file.read()
        text = await transcribe_audio_bytes(data, file.filename or "speech.webm", cfg)
        if not text:
            raise HTTPException(
                status_code=501,
                detail="Server-side transcription requires OPENAI_API_KEY or faster-whisper.",
            )
        return {"text": text}

    @app.get("/api/workspace")
    async def workspace() -> dict[str, Any]:
        return {
            "timers": timer_manager.list_active(),
            "reminders": storage.list_reminders(include_completed=False),
            "notes": storage.list_notes(limit=30),
            "messages": storage.recent_messages(limit=30),
        }

    @app.post("/api/notes")
    async def create_note(body: NoteRequest) -> dict[str, Any]:
        if not body.content.strip():
            raise HTTPException(status_code=400, detail="Note content cannot be empty.")
        return storage.add_note(body.title, body.content)

    @app.delete("/api/notes/{note_id}")
    async def remove_note(note_id: int) -> dict[str, Any]:
        return {"ok": storage.delete_note(note_id)}

    @app.post("/api/reminders")
    async def create_reminder(body: ReminderRequest) -> dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="Reminder text cannot be empty.")
        return storage.add_reminder(body.text)

    @app.post("/api/reminders/{reminder_id}/complete")
    async def finish_reminder(reminder_id: int) -> dict[str, Any]:
        return {"ok": storage.complete_reminder(reminder_id)}

    @app.delete("/api/reminders/{reminder_id}")
    async def remove_reminder(reminder_id: int) -> dict[str, Any]:
        return {"ok": storage.delete_reminder(reminder_id)}

    @app.delete("/api/timers/{timer_id}")
    async def remove_timer(timer_id: str) -> dict[str, Any]:
        return {"canceled": timer_manager.cancel(timer_id)}

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await connections.connect(ws)
        active_provider = await resolve_provider(cfg)
        await ws.send_text(
            json.dumps(
                {
                    "type": "ready",
                    "active_provider": active_provider.name,
                    "settings": cfg.public_dict(),
                    "timers": timer_manager.list_active(),
                }
            )
        )

        async def emit(event: dict[str, Any]) -> None:
            await ws.send_text(json.dumps(event))

        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                mtype = msg.get("type")
                if mtype == "ping":
                    await emit({"type": "pong"})
                elif mtype == "command":
                    text = str(msg.get("text", "")).strip()
                    with_audio = bool(msg.get("with_audio", True))
                    if text:
                        await assistant.process_text(text, with_audio=with_audio, emit=emit)
                elif mtype == "confirm":
                    cid = str(msg.get("id", ""))
                    approved = bool(msg.get("approved", False))
                    result = await assistant.handle_confirmation(cid, approved, emit=emit)
                    await emit({"type": "response", **result.to_dict()})
                elif mtype == "reset":
                    assistant.reset_conversation()
                    await emit({"type": "reset_done"})
        except WebSocketDisconnect:
            connections.disconnect(ws)
        except Exception:  # noqa: BLE001
            connections.disconnect(ws)

    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
    return app


app = create_app()
