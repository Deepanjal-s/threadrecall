import json
from pathlib import Path

import pytest

from threadrecall.sift import FULL, SHORT, SKIP, decide, outline, sift

EXAMPLES = json.loads((Path(__file__).parent / "data" / "sift.json").read_text(encoding="utf-8"))


def test_stores_the_same_as_the_page():
    found = sift([[(message["role"], message["text"]) for message in chat] for chat in EXAMPLES])
    for chat, decisions in zip(EXAMPLES, found, strict=True):
        for message, decision in zip(chat, decisions, strict=True):
            assert (decision.how, decision.kept, list(decision.keywords)) == (
                message["how"], message["kept"], message["keywords"]), message["text"][:80]


@pytest.mark.parametrize("text", ["ok", "Thanks!", "yes please", "okay great, continue", "Got it, thank you so much!"])
def test_skips_small_talk(text):
    assert decide("user", text).how == SKIP


@pytest.mark.parametrize("text", [
    "ok, my exam is on Monday", "no, 25 seconds", "My sister starts college in June, can you help me choose a laptop?",
    "mera exam 5 June ko hai", "मेरी बहन दिल्ली में रहती है",
])
def test_keeps_what_the_person_says_about_themselves(text):
    assert decide("user", text).how == FULL


def test_shortens_a_general_question_but_not_a_personal_one():
    question = "Can you tell me how a hash table works " + "and what happens then " * 10
    assert decide("user", question).how == SHORT
    assert decide("user", f"I have an exam tomorrow. {question}").how == FULL


def test_a_short_reply_to_small_talk_is_small_talk():
    assert decide("assistant", "Happy to help. Tell me when you need more.", "ok thanks").how == SKIP
    assert decide("assistant", "Canberra is the capital.", "What is the capital?").how == FULL


def test_outline_leaves_out_code():
    text = "Use this function. It is fast.\n```\nsecret()\n```\n1. Call it with one number and nothing else\nNotes:"
    assert outline(text) == "Use this function.\nCall it with one number and\nNotes:"


def test_rare_words_come_from_the_part_that_is_left_out():
    reply = "Here is a plan. " + "Take the early train to Kochi and book the seats soon. " * 3
    (decisions,) = sift([[("user", "Any plan for the trip?"), ("assistant", reply)]])
    assert decisions[1].how == SHORT
    assert "kochi" in decisions[1].keywords and "plan" not in decisions[1].keywords
