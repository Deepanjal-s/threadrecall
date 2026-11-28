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

