from contextlib import closing

import pytest

from leanmem import Store


def test_store_roundtrip(tmp_path):
    path = tmp_path / "history.sqlite3"
    with closing(Store(path)) as store:
        last = store.add("later", "user", "third", "2025-03-01")
        first, second = store.add_session(
            "earlier", [("user", "first"), ("assistant", "second")], "2025-01-01"
        )
    with closing(Store(path)) as store:
        messages = store.export()
        assert [message.id for message in messages] == [first, second, last]
        assert [message.content for message in messages] == ["first", "second", "third"]
        assert messages[1].session_id == "earlier"
        assert messages[1].role == "assistant"
        assert store.delete(second)
        assert not store.delete(second)
        assert [message.id for message in store.export()] == [first, last]
        assert store.add("later", "user", "fourth") > last


def test_session_write_is_atomic():
    with closing(Store()) as store:
        with pytest.raises(ValueError):
            store.add_session("one", [("user", "first"), ("invalid",)])
        assert store.export() == []



def test_store_migrates_legacy_turn_order_and_keeps_possible_gaps(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO messages VALUES (1, 's', 'user', 'first', '2025-01-03');
            INSERT INTO messages VALUES (2, 'other', 'system', 'interleaved', '2025-01-02');
            INSERT INTO messages VALUES (3, 's', 'assistant', 'reply', '2025-01-01');
            INSERT INTO messages VALUES (5, 's', 'user', 'later', '2025-01-04');
        """)
    with closing(Store(path)) as store:
        latest = store.add("s", "assistant", "final reply", "2025-01-05")
        indices = {message.id: message.turn_index for message in store.export()}
        assert indices[3] == indices[1] + 1
        assert indices[5] > indices[3] + 1
        assert indices[latest] == indices[5] + 1


def test_sqlite_busy_timeout_is_configured():
    with closing(Store()) as store:
        assert store._db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
