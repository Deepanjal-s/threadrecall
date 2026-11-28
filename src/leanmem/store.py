"""SQLite storage for message history."""
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Message:
    id: int
    session_id: str
    role: str
    content: str
    created_at: str


def _timestamp(value: str | None) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc).isoformat(timespec="microseconds")


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def _insert(self, session_id: str, role: str, content: str, created_at: str) -> int:
        cursor = self._db.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, role, content, created_at),
        )
        return cursor.lastrowid

    def add(self, session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        with self._db:
            return self._insert(session_id, role, content, _timestamp(created_at))

    def add_session(
        self, session_id: str, messages: Iterable[tuple[str, str]], created_at: str | None = None
    ) -> list[int]:
        """Append role/content pairs atomically in their conversation order."""
        timestamp = _timestamp(created_at)
        with self._db:
            return [self._insert(session_id, role, content, timestamp) for role, content in messages]

    def delete(self, message_id: int) -> bool:
        with self._db:
            return bool(self._db.execute("DELETE FROM messages WHERE id = ?", (message_id,)).rowcount)

    def export(self) -> list[Message]:
        return [
            Message(**row)
            for row in self._db.execute("SELECT * FROM messages ORDER BY created_at, id")
        ]

    def close(self) -> None:
        self._db.close()

