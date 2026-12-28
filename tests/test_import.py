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
        assert (done.chats, done.new_chats, done.messages, done.shortened, done.skipped) == (1, 1, 6, 1, 2)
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
    turns = [("user", "My plan has mangoes."), ("user", "thanks"), ("assistant", REPLY)]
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
        assert memory.import_chats(export(chatgpt("Trip", TURNS), chatgpt("Other", TURNS[:1]))).new_chats == 1
        assert sum(message.content.startswith("My train") for message in memory.store.export()) == 1


def test_forgetting_one_of_two_equal_replies_keeps_the_other(export):
    turns = [("user", "I passed maths."), ("assistant", "Well done!"), ("user", "I passed physics."), ("assistant", "Well done!")]
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Exams", turns)))
        first = next(message for message in memory.store.export() if message.content == "Well done!")
        memory.forget(first.id)
        memory.import_chats(export(chatgpt("Exams", [*turns, ("user", "Next is chemistry.")])))
        contents = [message.content for message in memory.store.export()]
        assert contents == ["I passed maths.", "I passed physics.", "Well done!", "Next is chemistry."]


def test_an_older_export_removes_nothing(export):
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Trip", TURNS)))
        before = memory.store.export()
        assert memory.import_chats(export(chatgpt("Trip", TURNS[:2]), chatgpt("Dog", [("user", "My dog is Bruno.")]))).new_chats == 1
        assert [message for message in memory.store.export() if message.session_id == "Trip"] == before


def test_a_complete_chat_is_never_shortened(export):
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Trip", TURNS[:2])), everything=True)
        assert memory.import_chats(export(chatgpt("Trip", TURNS[:2]))).new_chats == 0
        done = memory.import_chats(export(chatgpt("Trip", TURNS), chatgpt("Other", TURNS)))
        assert (done.new_chats, done.shortened) == (2, 1)
        stored = [message.session_id for message in memory.store.export() if message.content == REPLY]
        assert stored == ["Trip"]


def test_everything_completes_a_shortened_chat(export):
    with closing(Memory()) as memory:
        memory.import_chats(export(chatgpt("Trip", TURNS)))
        assert memory.import_chats(export(chatgpt("Trip", TURNS)), everything=True).new_chats == 1
        assert REPLY in {message.content for message in memory.store.export()}


def test_a_short_answer_brings_its_question(export):
    turns = [("user", "What helps against an infection?"), ("assistant", "Often amoxicillin. Are you allergic to penicillin?"),
             ("user", "Yes"), ("assistant", "Then do not take amoxicillin.")]
    with closing(Memory()) as memory:
        done = memory.import_chats(export(chatgpt("Medicine", turns)))
        assert done.skipped == 0
        answer = memory.recall("am I allergic to penicillin?")[0].message
        assert (answer.role, answer.content) == ("user", "(Are you allergic to penicillin?) Yes")


def test_half_an_emoji_does_not_stop_the_import(export):
    chats = [chatgpt("One \ud83d", [("user", "My cat \ud83d is Mia.")]), chatgpt("Two", [("user", "My dog is Bruno.")])]
    with closing(Memory()) as memory:
        assert memory.import_chats(export(*chats)).new_chats == 2
        assert {message.content for message in memory.store.export()} == {"My cat \ufffd is Mia.", "My dog is Bruno."}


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


def test_max_tokens_always_gives_the_best_message():
    with closing(Memory()) as memory:
        memory.remember("Loan", "user", "My loan is for a flat in Pune. " + "It has many small details. " * 80)
        memory.remember("Tea", "user", "I like a loan word such as tea.")
        for tokens in (30, 100, 400):
            (first, *_) = memory.exchanges("loan flat Pune", max_tokens=tokens)[0]
            assert first.content.startswith("My loan is for a flat") and first.content.endswith("…")
            assert len(memory.context("loan flat Pune", max_tokens=tokens)) / 4 <= tokens
        # The reply itself matches best, so it is there although it needs more than a third of the space.
        memory.remember("Bread", "user", "How long?")
        memory.remember("Bread", "assistant", "Sourdough bread rests for nine hours. " + "Then fold it again. " * 60)
        assert "Sourdough bread rests" in memory.context("sourdough bread rests", max_tokens=500)
        (exchange,) = memory.exchanges("sourdough bread rests", max_tokens=300)
        assert sum(len(message.content) for message in exchange if message.role == "assistant") / 4 <= 150


def test_cli_import(tmp_path, export, capsys):
    base = ["--db", str(tmp_path / "chat.sqlite3")]
    assert cli.main([*base, "import", str(export(chatgpt("Coast trip", TURNS)))]) == 0
    output = capsys.readouterr().out
    assert "1 chats with 6 messages, 1 of the chats are new or changed." in output
    assert "3 messages in full, 1 shortened, 2 skipped." in output
    assert cli.main([*base, "recall", "train", "--tokens", "500"]) == 0
    assert "14 March" in capsys.readouterr().out


def test_cli_import_explains_a_wrong_file(tmp_path, capsys):
    wrong = tmp_path / "wrong.json"
    wrong.write_text("hello", encoding="utf-8")
    damaged = tmp_path / "damaged.zip"
    damaged.write_bytes(b"PK\x03\x04 and then the download stopped")
    for path in (wrong, damaged, tmp_path / "missing.zip"):
        with pytest.raises(SystemExit) as exc:
            cli.main(["--db", str(tmp_path / "chat.sqlite3"), "import", str(path)])
        assert exc.value.code == 1
    error = capsys.readouterr().err
    assert "not an export" in error and "download it again" in error and "missing.zip" in error
