"""Integration tests for FastAPI REST endpoints and WebSocket chat flow."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from jarvis.config import Settings
from jarvis.server import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        provider="fallback",
        tts_provider="browser",
        data_dir=tmp_path,
        screenshot_dir=tmp_path / "shots",
        local_mic=False,
    )
    return TestClient(create_app(settings))


def test_index_and_status(tmp_path: Path):
    client = _make_client(tmp_path)

    home = client.get("/")
    assert home.status_code == 200
    assert "JARVIS" in home.text

    status = client.get("/api/status")
    assert status.status_code == 200
    body = status.json()
    assert body["ok"] is True
    assert body["active_provider"] == "fallback"
    assert body["tools_count"] >= 20


def test_chat_and_workspace_api(tmp_path: Path):
    client = _make_client(tmp_path)

    chat = client.post("/api/chat", json={"text": "Take a note: test sky orb", "with_audio": False})
    assert chat.status_code == 200
    assert "Saved note" in chat.json()["reply"]

    ws_data = client.get("/api/workspace").json()
    assert len(ws_data["notes"]) == 1
    note_id = ws_data["notes"][0]["id"]

    deleted = client.delete(f"/api/notes/{note_id}")
    assert deleted.json()["ok"] is True


def test_settings_override(tmp_path: Path):
    client = _make_client(tmp_path)
    res = client.post(
        "/api/settings",
        json={"updates": {"wake_word": "friday", "default_city": "Bengaluru"}},
    )
    assert res.status_code == 200
    settings = res.json()["settings"]
    assert settings["wake_word"] == "friday"
    assert settings["default_city"] == "Bengaluru"


def test_websocket_command_flow(tmp_path: Path):
    client = _make_client(tmp_path)
    with client.websocket_connect("/ws") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"

        ws.send_json({"type": "command", "text": "What is 9 + 11?", "with_audio": False})
        seen_types = []
        response = None
        for _ in range(5):
            event = ws.receive_json()
            seen_types.append(event["type"])
            if event["type"] == "response":
                response = event
                break

        assert "action" in seen_types
        assert response is not None
        assert "20" in response["reply"]
