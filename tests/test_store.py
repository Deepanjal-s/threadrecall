import sqlite3
from contextlib import closing

import pytest

from threadrecall import Memory, Store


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


@pytest.mark.parametrize(
    "session_id, role, content, field",
    [
        (b"one", "user", "second", "session_id"),
        ("one", b"user", "second", "role"),
        ("one", "user", b"second", "content"),
    ],
)
def test_session_rejects_non_strings_before_writing(session_id, role, content, field):
    with closing(Store()) as store:
        statements = []
        store._db.set_trace_callback(statements.append)
        with pytest.raises(TypeError, match=field):
            store.add_session(session_id, [("user", "first"), (role, content)])
        assert statements == []
        assert store.export() == []


def test_add_session_consumes_generator_before_locking():
    with closing(Store()) as store:
        def messages():
            assert not store._lock.locked()
            yield "user", "question"
            assert not store._lock.locked()
            yield "assistant", "answer"

        assert len(store.add_session("one", messages())) == 2


def test_recall_reads_legacy_blob_content(tmp_path):
    path = tmp_path / "history.sqlite3"
    with closing(Memory(path)) as memory:
        question = memory.remember("s", "user", "quokka")
        reply = memory.remember("s", "assistant", "answer")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE messages SET content = ? WHERE id = ?", (b"quokka", question))
            db.execute("UPDATE messages SET content = ? WHERE id = ?", (b"answer\xff", reply))
        assert "quokka" in memory.context("quokka")
        assert "answer\ufffd" in memory.context("quokka")



def test_store_migrates_legacy_turn_order_and_keeps_possible_gaps(tmp_path):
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
