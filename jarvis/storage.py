"""SQLite persistence for Jarvis notes, reminders, and conversation logs."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Storage:
    """Lightweight thread-safe SQLite store for notes, reminders, and history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    due_at TEXT,
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Notes ---
    def add_note(self, title: str, content: str) -> dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
                (title.strip(), content.strip(), created_at),
            )
            note_id = cur.lastrowid
        return {"id": note_id, "title": title.strip(), "content": content.strip(), "created_at": created_at}

    def list_notes(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM notes ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def search_notes(self, query: str) -> list[dict[str, Any]]:
        pattern = f"%{query.strip()}%"
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM notes "
                "WHERE title LIKE ? OR content LIKE ? ORDER BY id DESC LIMIT 30",
                (pattern, pattern),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_note(self, note_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            return cur.rowcount > 0

    # --- Reminders ---
    def add_reminder(self, text: str, due_at: str | None = None) -> dict[str, Any]:
        created_at = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (text, due_at, completed, created_at) VALUES (?, ?, 0, ?)",
                (text.strip(), due_at, created_at),
            )
            reminder_id = cur.lastrowid
        return {
            "id": reminder_id,
            "text": text.strip(),
            "due_at": due_at,
            "completed": False,
            "created_at": created_at,
        }

    def list_reminders(self, include_completed: bool = False) -> list[dict[str, Any]]:
        query = "SELECT id, text, due_at, completed, created_at FROM reminders"
        if not include_completed:
            query += " WHERE completed = 0"
        query += " ORDER BY id DESC LIMIT 50"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [
            {**dict(row), "completed": bool(row["completed"])}
            for row in rows
        ]

    def complete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE reminders SET completed = 1 WHERE id = ?",
                (reminder_id,),
            )
            return cur.rowcount > 0

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            return cur.rowcount > 0

    # --- Conversation History ---
    def add_message(self, role: str, content: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                (role, content, _utc_now()),
            )

    def recent_messages(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content, created_at FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def clear_messages(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM messages")
