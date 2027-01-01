"""Unit tests for Jarvis tools and safety guardrails."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis.config import Settings
from jarvis.storage import Storage
from jarvis.tools import build_tool_registry
from jarvis.tools.productivity_tools import TimerManager, safe_eval_math
from jarvis.tools.system_tools import normalize_url
from jarvis.voice.wake_word import strip_wake_word


def _make_registry(tmp_path: Path):
    settings = Settings(data_dir=tmp_path, screenshot_dir=tmp_path / "shots")
    storage = Storage(tmp_path / "jarvis.db")
    timers = TimerManager()
    return build_tool_registry(settings, storage, timers), storage, timers


def test_safe_eval_math():
    assert safe_eval_math("25 * 48") == 1200
    assert safe_eval_math("(10 + 5) / 3") == 5
    assert safe_eval_math("2 ^ 10") == 1024
    with pytest.raises(ValueError):
        safe_eval_math("__import__('os').system('ls')")
    with pytest.raises(ValueError):
        safe_eval_math("2 ** 1000")


def test_normalize_url():
    assert normalize_url("github") == "https://github.com"
    assert normalize_url("example.com") == "https://example.com"
    assert normalize_url("https://openai.com") == "https://openai.com"
    assert normalize_url("file:///etc/passwd") is None
    assert normalize_url("javascript:alert(1)") is None


def test_strip_wake_word():
    assert strip_wake_word("Hey Jarvis what time is it") == (True, "what time is it")
    assert strip_wake_word("Jarvis, open GitHub") == (True, "open GitHub")
    assert strip_wake_word("ok jervis set a timer") == (True, "set a timer")
    assert strip_wake_word("What is the weather?") == (False, "What is the weather?")


async def test_notes_and_reminders_crud(tmp_path: Path):
    registry, _storage, _timers = _make_registry(tmp_path)

    res = await registry.execute("take_note", {"title": "Ideas", "content": "Build Jarvis orb"})
    assert res.ok
    note_id = res.data["id"]

    listed = await registry.execute("list_notes")
    assert listed.ok
    assert any(n["id"] == note_id for n in listed.data["notes"])

    found = await registry.execute("search_notes", {"query": "orb"})
    assert found.ok
    assert len(found.data["notes"]) == 1

    rem = await registry.execute("add_reminder", {"text": "Push to GitHub", "when_minutes": 10})
    assert rem.ok
    rem_id = rem.data["id"]

    done = await registry.execute("complete_reminder", {"reminder_id": rem_id})
    assert done.ok

    remaining = await registry.execute("list_reminders")
    assert remaining.data["reminders"] == []


async def test_timers(tmp_path: Path):
    registry, _storage, timers = _make_registry(tmp_path)

    created = await registry.execute("set_timer", {"seconds": 60, "label": "Tea"})
    assert created.ok
    tid = created.data["id"]

    listed = await registry.execute("list_timers")
    assert len(listed.data["timers"]) == 1
    assert listed.data["timers"][0]["label"] == "Tea"

    canceled = await registry.execute("cancel_timer", {"timer_id": tid})
    assert canceled.ok
    assert timers.list_active() == []


async def test_power_action_requires_confirmation(tmp_path: Path):
    registry, _storage, _timers = _make_registry(tmp_path)
    res = await registry.execute("power_action", {"action": "lock"})
    assert not res.ok
    assert res.needs_confirmation
    assert "confirm" in res.summary.lower()


async def test_safe_command_blocks_dangerous_commands(tmp_path: Path):
    registry, _storage, _timers = _make_registry(tmp_path)

    blocked_rm = await registry.execute("run_safe_command", {"command": "rm -rf /"})
    assert not blocked_rm.ok
    assert "blocked" in blocked_rm.summary.lower()

    blocked_pipe = await registry.execute("run_safe_command", {"command": "ls | grep foo"})
    assert not blocked_pipe.ok

    blocked_git_push = await registry.execute("run_safe_command", {"command": "git push origin main"})
    assert not blocked_git_push.ok

    ok_pwd = await registry.execute("run_safe_command", {"command": "pwd"})
    assert ok_pwd.ok


async def test_system_stats_and_datetime(tmp_path: Path):
    registry, _storage, _timers = _make_registry(tmp_path)

    stats = await registry.execute("get_system_stats")
    assert stats.ok
    assert "os" in stats.data

    dt = await registry.execute("get_current_datetime")
    assert dt.ok
    assert "time" in dt.data
