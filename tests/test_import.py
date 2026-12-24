import json
import sqlite3
from contextlib import closing

import pytest
from test_exports import chatgpt

from threadrecall import Memory, cli

REPLY = "Book early for the coast.\n\n1. Train - the seats are gone two months before the summer\n2. Room - ask the college house first, it is quiet and cheap\n\nTake Malayalam phrases along."
TURNS = [("user", "My train to Kochi is on 14 March."), ("assistant", REPLY), ("user", "ok thanks"), ("assistant", "You're welcome!"),
         ("user", "My sister joins me in Munnar."), ("assistant", "Great.")]


@pytest.fixture
def export(tmp_path):
    path = tmp_path / "conversations.json"

    def write(*chats):
        path.write_text(json.dumps(chats), encoding="utf-8")
        return path

    return write


def test_import_stores_an_outline_that_can_be_found(export):
    with closing(Memory()) as memory:
        done = memory.import_chats(export(chatgpt("Coast trip", TURNS)))
        assert (done.chats, done.new_chats, done.messages, done.shortened, done.skipped) == (1, 1, 6, 1, 3)
        assert done.stored_letters < done.letters
        # "phrases" is only in the part that was left out. It finds the reply but is not shown.
        context = memory.context("which phrases?")
        assert "My train to Kochi" in context and "Book early for the coast." in context and "phrases" not in context
        assert "| Coast trip] user: My train" in context


def test_import_everything_keeps_the_full_text(export):
    with closing(Memory()) as memory:
        done = memory.import_chats(export(chatgpt("Coast trip", TURNS)), everything=True)
        assert (done.shortened, done.skipped, done.stored_letters) == (0, 0, done.letters)
        assert "Take Malayalam phrases along." in memory.context("phrases")


def test_a_skipped_message_leaves_a_gap(export):
    turns = [("user", "My plan has mangoes."), ("assistant", "ok"), ("user", "thanks"), ("assistant", REPLY)]
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Gap", turns)))
        (exchange,) = memory.exchanges("mangoes")
        assert [message.role for message in exchange] == ["user"]


def test_the_title_counts_in_the_search(export):
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Guitar strings", [("user", "Mine broke yesterday."), ("assistant", "Buy steel ones.")])))
        assert memory.recall("guitar")[0].message.content == "Mine broke yesterday."


def test_import_again_replaces_only_what_changed(export):
    old, same = chatgpt("Old", TURNS[:2]), chatgpt("Same", [("user", "I like tea.")])
    with closing(Memory()) as memory:
        assert memory.import_chats(export(old, same)).new_chats == 2
        note = memory.remember("Old", "user", "My own note about Kochi.")
        before = {message.id for message in memory.store.export() if message.session_id == "Same"}
        assert memory.import_chats(export(old, same)).new_chats == 0
        assert memory.import_chats(export(chatgpt("Old", TURNS), same)).new_chats == 1
        stored = memory.store.export()
        assert [message.content for message in stored].count("My train to Kochi is on 14 March.") == 1
        assert note in {message.id for message in stored}
        assert {message.id for message in stored if message.session_id == "Same"} == before


def test_what_was_forgotten_does_not_come_back(export):
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Trip", TURNS[:2])))
        (train,) = [message for message in memory.store.export() if "14 March" in message.content]
        assert memory.forget(train.id)
        assert memory.import_chats(export(chatgpt("Trip", TURNS))).new_chats == 1
        assert memory.import_chats(export(chatgpt("Trip", TURNS)), everything=True).new_chats == 1
        contents = [message.content for message in memory.store.export()]
        assert contents and not any("14 March" in content and content.startswith("My train") for content in contents)
        assert memory.import_chats(export(chatgpt("Trip", TURNS), chatgpt("Other", TURNS[:1]))).new_chats == 2
        assert sum(message.content.startswith("My train") for message in memory.store.export()) == 1


def test_chats_with_the_same_title_stay_apart(export):
    first, second = chatgpt("New chat", [("user", "I like tea.")]), chatgpt("New chat", [("user", "I like coffee.")])
    second["conversation_id"] = "other"
    with closing(Memory()) as memory:
        memory.remember("New chat", "user", "I like water.")
        memory.import_chats(export(first, second))
        assert {message.session_id for message in memory.store.export()} == {"New chat", "New chat (2)", "New chat (3)"}


def test_an_older_database_can_import(tmp_path, export):
    path = tmp_path / "old.sqlite3"
    with closing(Memory(path)) as memory:
        memory.remember("s1", "user", "I play badminton.")
    with closing(sqlite3.connect(path)) as db:
        db.executescript("DROP TABLE imported_messages; DROP TABLE imported_chats;")
    with closing(Memory(path)) as memory:
        memory.import_chats(export(chatgpt("Trip", TURNS)))
        assert "badminton" in memory.context("badminton") and "Kochi" in memory.context("Kochi")


def test_max_tokens_fills_the_space_with_the_best_exchanges():
    with closing(Memory()) as memory:
        for number in range(12):
            memory.remember(f"s{number}", "user", f"My tea {'tea ' * (number % 3)}number {number} is green.")
        size = lambda tokens: len(memory.context("tea", max_tokens=tokens)) / 4
        assert len(memory.exchanges("tea")) == 5
        assert len(memory.exchanges("tea", max_tokens=10_000)) == 12
        assert 40 < size(60) <= 60
        assert len(memory.exchanges("tea", max_tokens=1)) == 1
        assert len(memory.exchanges("tea", k=2, max_tokens=10_000)) == 2
        assert memory.exchanges("coffee", max_tokens=100) == []


def test_max_tokens_takes_the_users_messages_before_long_replies():
    with closing(Memory()) as memory:
        for number in range(4):
            memory.remember(f"s{number}", "user", f"My tea order number {number}.")
            memory.remember(f"s{number}", "assistant", f"Reply {number}. " + "tea words " * 60)
        roles = lambda query, tokens: [message.role for exchange in memory.exchanges(query, max_tokens=tokens) for message in exchange]
        assert roles("tea order", 300).count("user") == 4 and roles("tea order", 300).count("assistant") == 1
        assert roles("tea order", 1000).count("assistant") == 4
        # The question asks for the words of the assistant, so the reply of the best exchange goes first.
        assert "assistant" in roles("what did you say about my tea order?", 200)
        assert roles("tea order", 200) == ["user"] * 4


def test_cli_import(tmp_path, export, capsys):
    base = ["--db", str(tmp_path / "chat.sqlite3")]
    assert cli.main([*base, "import", str(export(chatgpt("Coast trip", TURNS)))]) == 0
    output = capsys.readouterr().out
    assert "1 chats with 6 messages, 1 of the chats are new or changed." in output
    assert "2 messages in full, 1 shortened, 3 skipped." in output
    assert cli.main([*base, "recall", "train", "--tokens", "500"]) == 0
    assert "14 March" in capsys.readouterr().out


def test_cli_import_explains_a_wrong_file(tmp_path, capsys):
    wrong = tmp_path / "wrong.json"
    wrong.write_text("hello", encoding="utf-8")
    for path in (wrong, tmp_path / "missing.zip"):
        with pytest.raises(SystemExit) as exc:
            cli.main(["--db", str(tmp_path / "chat.sqlite3"), "import", str(path)])
        assert exc.value.code == 1
    assert "not an export" in capsys.readouterr().err
