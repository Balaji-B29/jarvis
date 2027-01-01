"""Productivity tools: timers, reminders, notes, clipboard, file search, calculator, datetime."""

from __future__ import annotations

import ast
import asyncio
import operator
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from jarvis.storage import Storage
from jarvis.tools.registry import ToolDefinition, ToolRegistry

try:
    import pyperclip
except ImportError:  # pragma: no cover
    pyperclip = None

TimerCallback = Callable[[dict[str, Any]], Awaitable[None]]

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def safe_eval_math(expression: str) -> float | int:
    """Safely evaluate basic arithmetic expressions via AST."""
    cleaned = expression.strip().replace("×", "*").replace("÷", "/").replace("^", "**")
    if len(cleaned) > 120:
        raise ValueError("Expression is too long.")
    tree = ast.parse(cleaned, mode="eval")

    def _eval(node: ast.AST) -> float | int:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("Exponent is too large.")
            return _SAFE_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return _SAFE_OPS[type(node.op)](_eval(node.operand))
        raise ValueError("Only basic arithmetic operations are supported.")

    result = _eval(tree)
    if isinstance(result, float) and result.is_integer():
        return int(result)
    return round(result, 6) if isinstance(result, float) else result


@dataclass
class ActiveTimer:
    timer_id: str
    label: str
    duration_seconds: int
    ends_at: float
    task: asyncio.Task[None] | None = None

    def to_dict(self) -> dict[str, Any]:
        remaining = max(0, int(round(self.ends_at - time.time())))
        return {
            "id": self.timer_id,
            "label": self.label,
            "duration_seconds": self.duration_seconds,
            "remaining_seconds": remaining,
            "ends_at": self.ends_at,
        }


class TimerManager:
    """Manages active countdown timers and notifies listeners when they finish."""

    def __init__(self) -> None:
        self._timers: dict[str, ActiveTimer] = {}
        self._on_complete: TimerCallback | None = None

    def set_callback(self, callback: TimerCallback) -> None:
        self._on_complete = callback

    def create(self, seconds: int, label: str = "Timer") -> dict[str, Any]:
        secs = max(1, min(86400, int(seconds)))
        tid = uuid.uuid4().hex[:8]
        ends_at = time.time() + secs
        timer = ActiveTimer(timer_id=tid, label=label.strip() or "Timer", duration_seconds=secs, ends_at=ends_at)

        async def _runner() -> None:
            try:
                await asyncio.sleep(secs)
                self._timers.pop(tid, None)
                if self._on_complete:
                    await self._on_complete(
                        {
                            "id": tid,
                            "label": timer.label,
                            "duration_seconds": secs,
                            "message": f"Your {timer.label.lower()} is done!",
                        }
                    )
            except asyncio.CancelledError:
                self._timers.pop(tid, None)

        try:
            loop = asyncio.get_running_loop()
            timer.task = loop.create_task(_runner())
        except RuntimeError:
            pass

        self._timers[tid] = timer
        return timer.to_dict()

    def list_active(self) -> list[dict[str, Any]]:
        now = time.time()
        expired = [tid for tid, t in self._timers.items() if t.ends_at <= now]
        for tid in expired:
            self._timers.pop(tid, None)
        return [t.to_dict() for t in self._timers.values()]

    def cancel(self, timer_id: str = "") -> int:
        if timer_id:
            timer = self._timers.pop(timer_id, None)
            if not timer:
                return 0
            if timer.task:
                timer.task.cancel()
            return 1
        count = len(self._timers)
        for timer in list(self._timers.values()):
            if timer.task:
                timer.task.cancel()
        self._timers.clear()
        return count


def _format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    hours, mins = divmod(mins, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if mins:
        parts.append(f"{mins} minute{'s' if mins != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " and ".join(parts)


def _clipboard_read() -> tuple[bool, str]:
    if pyperclip is not None:
        try:
            return True, pyperclip.paste()
        except Exception:  # noqa: BLE001
            pass
    for cmd in (["pbpaste"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-ob"]):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                return True, proc.stdout
    return False, "Clipboard access is not available in this environment."


def _clipboard_write(text: str) -> tuple[bool, str]:
    if pyperclip is not None:
        try:
            pyperclip.copy(text)
            return True, "Copied to clipboard."
        except Exception:  # noqa: BLE001
            pass
    for cmd in (["pbcopy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"], ["clip"]):
        if shutil.which(cmd[0]):
            proc = subprocess.run(cmd, input=text, text=True, capture_output=True, check=False)
            if proc.returncode == 0:
                return True, "Copied to clipboard."
    return False, "Clipboard access is not available in this environment."


def register_productivity_tools(
    registry: ToolRegistry,
    storage: Storage,
    timer_manager: TimerManager,
) -> None:
    def _get_datetime() -> dict[str, Any]:
        now = datetime.now().astimezone()
        tz = now.tzname() or "local time"
        formatted_time = now.strftime("%I:%M %p").lstrip("0")
        formatted_date = now.strftime("%A, %B %d, %Y")
        return {
            "ok": True,
            "summary": f"It's {formatted_time} on {formatted_date} ({tz}).",
            "data": {"iso": now.isoformat(), "time": formatted_time, "date": formatted_date, "tz": tz},
        }

    registry.register(
        ToolDefinition(
            name="get_current_datetime",
            description="Get the current local time, date, day of week, and timezone.",
            category="productivity",
            parameters={"type": "object", "properties": {}},
            handler=_get_datetime,
        )
    )

    def _calculate(expression: str) -> dict[str, Any]:
        try:
            value = safe_eval_math(expression)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "summary": f"I couldn't calculate '{expression}': {exc}"}
        return {
            "ok": True,
            "summary": f"The answer is {value}.",
            "data": {"expression": expression, "result": value},
        }

    registry.register(
        ToolDefinition(
            name="calculate",
            description="Safely evaluate a math expression (e.g., '25 * 48', '(100 + 35) / 3').",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "Arithmetic expression to evaluate."}
                },
                "required": ["expression"],
            },
            handler=_calculate,
        )
    )

    def _set_timer(seconds: int, label: str = "Timer") -> dict[str, Any]:
        info = timer_manager.create(seconds, label)
        return {
            "ok": True,
            "summary": f"Timer set for {_format_duration(info['duration_seconds'])}"
            + (f" ({info['label']})." if info["label"] != "Timer" else "."),
            "data": info,
        }

    registry.register(
        ToolDefinition(
            name="set_timer",
            description="Start a countdown timer for a given number of seconds with an optional label.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "seconds": {"type": "integer", "description": "Duration in seconds."},
                    "label": {"type": "string", "description": "Optional label for the timer."},
                },
                "required": ["seconds"],
            },
            handler=_set_timer,
        )
    )

    def _list_timers() -> dict[str, Any]:
        timers = timer_manager.list_active()
        if not timers:
            return {"ok": True, "summary": "You don't have any active timers.", "data": {"timers": []}}
        desc = ", ".join(f"{t['label']}: {_format_duration(t['remaining_seconds'])} left" for t in timers)
        return {"ok": True, "summary": f"Active timers — {desc}.", "data": {"timers": timers}}

    registry.register(
        ToolDefinition(
            name="list_timers",
            description="List all active countdown timers and their remaining time.",
            category="productivity",
            parameters={"type": "object", "properties": {}},
            handler=_list_timers,
        )
    )

    def _cancel_timer(timer_id: str = "") -> dict[str, Any]:
        count = timer_manager.cancel(timer_id)
        if count == 0:
            return {"ok": False, "summary": "No matching active timers were found."}
        return {"ok": True, "summary": f"Canceled {count} timer{'s' if count != 1 else ''}.", "data": {"canceled": count}}

    registry.register(
        ToolDefinition(
            name="cancel_timer",
            description="Cancel a specific timer by ID, or cancel all active timers if omitted.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "timer_id": {"type": "string", "description": "Optional timer ID to cancel."}
                },
            },
            handler=_cancel_timer,
        )
    )

    def _add_reminder(text: str, when_minutes: int | None = None) -> dict[str, Any]:
        due_at = None
        if when_minutes and when_minutes > 0:
            due_at = (datetime.now(timezone.utc) + timedelta(minutes=when_minutes)).isoformat(timespec="seconds")
        reminder = storage.add_reminder(text, due_at=due_at)
        msg = f"I'll remind you to {reminder['text']}"
        if when_minutes and when_minutes > 0:
            msg += f" in {when_minutes} minute{'s' if when_minutes != 1 else ''}"
        msg += "."
        return {"ok": True, "summary": msg, "data": reminder}

    registry.register(
        ToolDefinition(
            name="add_reminder",
            description="Save a reminder, optionally due in a number of minutes from now.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "What to remember."},
                    "when_minutes": {"type": "integer", "description": "Optional minutes from now."},
                },
                "required": ["text"],
            },
            handler=_add_reminder,
        )
    )

    def _list_reminders() -> dict[str, Any]:
        items = storage.list_reminders(include_completed=False)
        if not items:
            return {"ok": True, "summary": "You have no open reminders.", "data": {"reminders": []}}
        spoken = "; ".join(r["text"] for r in items[:5])
        return {
            "ok": True,
            "summary": f"You have {len(items)} reminder{'s' if len(items) != 1 else ''}: {spoken}.",
            "data": {"reminders": items},
        }

    registry.register(
        ToolDefinition(
            name="list_reminders",
            description="List open reminders saved in Jarvis.",
            category="productivity",
            parameters={"type": "object", "properties": {}},
            handler=_list_reminders,
        )
    )

    def _complete_reminder(reminder_id: int) -> dict[str, Any]:
        ok = storage.complete_reminder(int(reminder_id))
        return {
            "ok": ok,
            "summary": "Marked that reminder as done." if ok else f"I couldn't find reminder #{reminder_id}.",
        }

    registry.register(
        ToolDefinition(
            name="complete_reminder",
            description="Mark a reminder as completed by its ID.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {"reminder_id": {"type": "integer", "description": "Reminder ID."}},
                "required": ["reminder_id"],
            },
            handler=_complete_reminder,
        )
    )

    def _take_note(title: str, content: str) -> dict[str, Any]:
        note = storage.add_note(title or "Quick Note", content)
        return {
            "ok": True,
            "summary": f"Saved note '{note['title']}'.",
            "data": note,
        }

    registry.register(
        ToolDefinition(
            name="take_note",
            description="Save a persistent note with a title and content.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short title for the note."},
                    "content": {"type": "string", "description": "Note body text."},
                },
                "required": ["content"],
            },
            handler=_take_note,
        )
    )

    def _list_notes() -> dict[str, Any]:
        notes = storage.list_notes(limit=20)
        if not notes:
            return {"ok": True, "summary": "You don't have any saved notes yet.", "data": {"notes": []}}
        titles = ", ".join(n["title"] for n in notes[:5])
        return {
            "ok": True,
            "summary": f"You have {len(notes)} note{'s' if len(notes) != 1 else ''}: {titles}.",
            "data": {"notes": notes},
        }

    registry.register(
        ToolDefinition(
            name="list_notes",
            description="List saved notes.",
            category="productivity",
            parameters={"type": "object", "properties": {}},
            handler=_list_notes,
        )
    )

    def _search_notes(query: str) -> dict[str, Any]:
        matches = storage.search_notes(query)
        if not matches:
            return {"ok": True, "summary": f"I didn't find any notes matching '{query}'.", "data": {"notes": []}}
        first = matches[0]
        return {
            "ok": True,
            "summary": f"Found {len(matches)} note{'s' if len(matches) != 1 else ''}. Top match: '{first['title']}' — {first['content'][:160]}",
            "data": {"notes": matches},
        }

    registry.register(
        ToolDefinition(
            name="search_notes",
            description="Search saved notes by keyword.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Search keyword."}},
                "required": ["query"],
            },
            handler=_search_notes,
        )
    )

    def _clipboard_action(action: str = "read", text: str = "") -> dict[str, Any]:
        act = action.strip().lower()
        if act == "write":
            if not text:
                return {"ok": False, "summary": "Tell me what text to copy to the clipboard."}
            ok, msg = _clipboard_write(text)
            return {"ok": ok, "summary": msg}
        ok, content = _clipboard_read()
        if not ok:
            return {"ok": False, "summary": content}
        preview = content[:200] + ("..." if len(content) > 200 else "")
        return {
            "ok": True,
            "summary": f"Your clipboard says: {preview}" if preview else "Your clipboard is empty.",
            "data": {"content": content[:2000]},
        }

    registry.register(
        ToolDefinition(
            name="clipboard_action",
            description="Read the current clipboard text or copy new text to the clipboard.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["read", "write"]},
                    "text": {"type": "string", "description": "Text to copy when action is 'write'."},
                },
                "required": ["action"],
            },
            handler=_clipboard_action,
        )
    )

    def _search_files(query: str, directory: str = "") -> dict[str, Any]:
        needle = query.strip().lower()
        if not needle:
            return {"ok": False, "summary": "Please tell me what filename to search for."}
        root = Path(directory).expanduser().resolve() if directory else Path.home()
        if not root.exists() or not root.is_dir():
            return {"ok": False, "summary": f"Directory '{root}' does not exist."}

        matches: list[str] = []
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", "Library"}
        scanned = 0
        max_scan = 4000

        for current_root, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
            for name in files:
                scanned += 1
                if needle in name.lower():
                    matches.append(str(Path(current_root) / name))
                    if len(matches) >= 10:
                        break
                if scanned >= max_scan:
                    break
            if len(matches) >= 10 or scanned >= max_scan:
                break

        if not matches:
            return {"ok": True, "summary": f"I couldn't find files matching '{query}' in {root.name}.", "data": {"files": []}}
        top = ", ".join(Path(p).name for p in matches[:4])
        return {
            "ok": True,
            "summary": f"Found {len(matches)} file{'s' if len(matches) != 1 else ''}: {top}.",
            "data": {"files": matches, "root": str(root)},
        }

    registry.register(
        ToolDefinition(
            name="search_files",
            description="Search for files by name within your home folder or a specified directory.",
            category="productivity",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Part of the filename to match."},
                    "directory": {"type": "string", "description": "Optional directory path."},
                },
                "required": ["query"],
            },
            handler=_search_files,
        )
    )
