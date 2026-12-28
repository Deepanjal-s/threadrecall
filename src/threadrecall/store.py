"""SQLite storage for message history."""
import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

ROLES = ("user", "assistant", "system", "tool")


# Python 3.10's fromisoformat accepts only part of ISO 8601, so timestamps are put in the form it reads.
_ISO = re.compile(
    r"(\d{4})(-?)(\d{2})\2(\d{2})"
    r"(?:[T ](\d{2})(?::?(\d{2})(?::?(\d{2})(?:[.,](\d+))?)?)?(?:([+-]\d{2}):?(\d{2})?|Z)?)?"
)


def _normalize(value: str) -> str:
    match = _ISO.fullmatch(value)
    if match is None:
        return value
    year, _, month, day, hour, minute, second, fraction, offset, offset_minute = match.groups()
    if hour is None:
        return f"{year}-{month}-{day}"
    zone = f"{offset}:{offset_minute or '00'}" if offset else "+00:00"  # no zone means UTC
    fraction = (fraction or "")[:6].ljust(6, "0")
    return f"{year}-{month}-{day}T{hour}:{minute or '00'}:{second or '00'}.{fraction}{zone}"


@dataclass(frozen=True)
class Message:
    id: int
    session_id: str
    role: str
    content: str
    created_at: str
    turn_index: int = 0
    keywords: str = ""  # searched, but not shown: rare words of an imported message that was shortened


def _timestamp(value: str | None) -> str:
    """Convert ISO 8601 dates and timestamps to UTC, treating naive times as UTC."""
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")
    try:
        date = datetime.fromisoformat(_normalize(value))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"created_at must be a valid ISO 8601 date or timestamp: {value!r}") from exc


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self._lock = Lock()
        self._version = 0
        self._db = sqlite3.connect(path, timeout=5.0, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        turn_index INTEGER NOT NULL
                    )
                """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS message_vectors (
                        message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                        model_name TEXT NOT NULL,
                        vector TEXT NOT NULL,
                        PRIMARY KEY (model_name, message_id)
                    )
                """)
                self._db.execute("""
                    CREATE INDEX IF NOT EXISTS message_vectors_message_id
                    ON message_vectors (message_id)
                """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS imported_messages (
                        message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
                        keywords TEXT NOT NULL,
                        digest BLOB NOT NULL
                    )
                """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS imported_chats (
                        source TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL UNIQUE,
                        digest TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        complete INTEGER NOT NULL
                    )
                """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS forgotten_imports (
                        session_id TEXT NOT NULL,
                        digest BLOB NOT NULL,
                        PRIMARY KEY (session_id, digest)
                    )
                """)
                columns = {row['name'] for row in self._db.execute('PRAGMA table_info(messages)')}
                legacy = "turn_index" not in columns
                if legacy:
                    # Missing legacy IDs might have belonged to this session. Preserve a gap.
                    self._db.execute("ALTER TABLE messages ADD COLUMN turn_index INTEGER NOT NULL DEFAULT 0")
                    self._db.execute("""
                        WITH turns AS (
                            SELECT id, ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY id)
                                + (id - ROW_NUMBER() OVER (ORDER BY id)) AS turn
                            FROM messages
                        )
                        UPDATE messages SET turn_index = (SELECT turn FROM turns WHERE turns.id = messages.id)
                    """)
                self._db.execute("""
                    CREATE TABLE IF NOT EXISTS session_turns (
                        session_id TEXT PRIMARY KEY,
                        last_turn INTEGER NOT NULL
                    )
                """)
                if legacy:
                    self._db.execute("""
                        INSERT INTO session_turns
                        WITH positions AS (
                            SELECT session_id, turn_index,
                                id - ROW_NUMBER() OVER (ORDER BY id) AS missing
                            FROM messages
                        )
                        SELECT session_id, MAX(turn_index) +
                            (SELECT seq FROM sqlite_sequence WHERE name = 'messages') -
                            (SELECT COUNT(*) FROM messages) - MAX(missing)
                        FROM positions GROUP BY session_id
                    """)
        except Exception:
            self._db.close()
            raise

    def _next_turn(self, session_id: str) -> None:
        self._db.execute("""
            INSERT INTO session_turns VALUES (?, 1)
            ON CONFLICT(session_id) DO UPDATE SET last_turn = last_turn + 1
        """, (session_id,))

    def _insert(self, session_id: str, role: str, content: str, created_at: str) -> int:
        self._next_turn(session_id)
        cursor = self._db.execute("""
            INSERT INTO messages (session_id, role, content, created_at, turn_index)
            VALUES (?, ?, ?, ?, (SELECT last_turn FROM session_turns WHERE session_id = ?))
        """, (session_id, role, content, created_at, session_id))
        return cursor.lastrowid

    def add(self, session_id: str, role: str, content: str, created_at: str | None = None) -> int:
        return self.add_session(session_id, [(role, content)], created_at)[0]

    def add_session(
        self, session_id: str, messages: Iterable[tuple[str, str]], created_at: str | None = None
    ) -> list[int]:
        """Append role/content pairs atomically in their conversation order."""
        if not isinstance(session_id, str):
            raise TypeError("session_id must be a string")
        timestamp = _timestamp(created_at)
        batch = []
        for role, content in messages:
            if not isinstance(role, str):
                raise TypeError("role must be a string")
            if not isinstance(content, str):
                raise TypeError("content must be a string")
            if role not in ROLES:
                raise ValueError(f"role must be one of: {', '.join(ROLES)}")
            batch.append((role, content))
        with self._lock:
            with self._db:
                ids = [self._insert(session_id, role, content, timestamp) for role, content in batch]
            if ids:
                self._version += 1
            return ids

    def import_chat(
        self, source: str, title: str, digest: str, updated_at: str | None, complete: bool,
        turns: Iterable[tuple[str, str, str | None, str, bytes] | None],
    ) -> bool:
        """Store an exported chat, or replace the version of an earlier export.

        A turn is (role, content, created_at, keywords, digest of the original text), or None for a skipped message,
        which leaves a gap. Returns False if this version or a newer one is stored already. Messages added by hand
        stay, and messages that were deleted do not come back. complete means that all of the text is stored.
        """
        updated_at = _timestamp(updated_at) if updated_at else ""
        rows = [turn and (*turn[:2], _timestamp(turn[2]), *turn[3:]) for turn in turns]
        with self._lock:
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                known = self._db.execute(
                    "SELECT * FROM imported_chats WHERE source = ?", (source,)).fetchone()
                if known and (updated_at < known["updated_at"]
                              or (known["digest"] == digest and known["complete"] >= complete)):
                    return False
                if known:
                    session_id = known["session_id"]
                    self._db.execute("""
                        DELETE FROM messages WHERE session_id = ? AND id IN (SELECT message_id FROM imported_messages)
                    """, (session_id,))
                else:
                    name = session_id = " ".join(title.split()) or "No title"
                    number = 1
                    while self._db.execute("""
                        SELECT 1 FROM session_turns WHERE session_id = ?1
                        UNION SELECT 1 FROM imported_chats WHERE session_id = ?1
                    """, (session_id,)).fetchone():
                        number += 1
                        session_id = f"{name} ({number})"
                forgotten = {row["digest"] for row in self._db.execute(
                    "SELECT digest FROM forgotten_imports WHERE session_id = ?", (session_id,))}
                self._next_turn(session_id)  # never pair a message with one that was there before
                for row in rows:
                    if row is None or row[4] in forgotten:
                        self._next_turn(session_id)
                        continue
                    message_id = self._insert(session_id, *row[:3])
                    self._db.execute("INSERT INTO imported_messages VALUES (?, ?, ?)", (message_id, *row[3:]))
                self._db.execute("INSERT OR REPLACE INTO imported_chats VALUES (?, ?, ?, ?, ?)",
                                 (source, session_id, digest, updated_at, complete))
            self._version += 1
            return True

    def complete_chats(self) -> set[str]:
        """The sources of the imported chats of which all text is stored."""
        with self._lock:
            return {row["source"] for row in self._db.execute("SELECT source FROM imported_chats WHERE complete")}

    def delete(self, message_id: int) -> bool:
        with self._lock:
            with self._db:
                self._db.execute("""
                    INSERT OR IGNORE INTO forgotten_imports
                    SELECT session_id, digest FROM messages JOIN imported_messages ON message_id = id WHERE id = ?
                """, (message_id,))
                deleted = bool(self._db.execute("DELETE FROM messages WHERE id = ?", (message_id,)).rowcount)
            if deleted:
                self._version += 1
            return deleted

    def _vectors(self, model_name: str) -> dict[int, list[float]]:
        with self._lock:
            return {
                message_id: json.loads(vector)
                for message_id, vector in self._db.execute(
                    "SELECT message_id, vector FROM message_vectors WHERE model_name = ?",
                    (model_name,),
                )
            }

    def _cache_vectors(self, model_name: str, vectors: Iterable[tuple[int, list[float]]]) -> None:
        with self._lock, self._db:
            # A message may have been deleted while its embedding was being computed.
            self._db.executemany("""
                INSERT INTO message_vectors (message_id, model_name, vector)
                SELECT id, ?, ? FROM messages WHERE id = ?
                ON CONFLICT(model_name, message_id) DO NOTHING
            """, ((model_name, json.dumps(vector), message_id) for message_id, vector in vectors))

    def _export(self) -> list[Message]:
        # Earlier releases accepted bytes in SQLite text columns.
        return [
            Message(**{
                name: value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
                for name, value in dict(row).items()
            })
            for row in self._db.execute("""
                SELECT messages.*, COALESCE(keywords, '') AS keywords
                FROM messages LEFT JOIN imported_messages ON message_id = messages.id
                ORDER BY created_at, messages.id
            """)
        ]

    def export(self) -> list[Message]:
        with self._lock:
            return self._export()

    def _snapshot(self, previous_version: tuple[int, int] | None) -> tuple[tuple[int, int], list[Message] | None]:
        with self._lock:
            # SQLite's counter detects commits made through other connections.
            version = (self._version, self._db.execute("PRAGMA data_version").fetchone()[0])
            return version, self._export() if version != previous_version else None

    def close(self) -> None:
        with self._lock:
            self._db.close()
