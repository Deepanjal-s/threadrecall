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
    "Should I take the offer in Pune with 9 lakh or stay in Chennai with 7 lakh? The home loan is 22 lakh, the wedding is "
    "on 12 February and mother needs dialysis twice a week in Chennai.",
])
def test_keeps_what_the_person_writes(text):
    assert decide("user", text).how == FULL


def test_cuts_a_very_long_message():
    decision = decide("user", "word " * 500)
    assert decision.how == SHORT and decision.kept.split() == ["word"] * 399 + ["word…"]


@pytest.mark.parametrize("before, text, stored", [
    ("Often amoxicillin. Are you allergic to penicillin?", "Yes", "(Are you allergic to penicillin?) Yes"),
    ("Tell me:\n1. Do you smoke?\n2. Any allergies?", "no, nuts", "(Do you smoke? Any allergies?) no, nuts"),
    ("Would you like a table?", "yes please", ""),
    ("What do you like to eat?", "thanks", ""),
    ("Which language do you use?", "What is a mutex?", "What is a mutex?"),
])
def test_a_short_answer_is_stored_with_its_question(before, text, stored):
    assert decide("user", text, ("assistant", before)).kept == stored


def test_skips_only_polite_replies():
    assert decide("assistant", "Happy to help. Tell me when you need more.", ("user", "ok thanks")).how == SKIP
    for before, text in (("What is the capital?", "Canberra."), ("Can I take both?", "No."), ("continue", "It is 42.")):
        assert decide("assistant", text, ("user", before)).how == FULL


def test_outline_holds_the_start_of_code():
    text = "Use this function. It is fast.\n```\nfind(1)\nsecret()\n```\n1. Call it with one number and nothing else\nNotes:"
    assert outline(text) == "Use this function.\nfind(1)\nCall it with one number and…\nNotes:"


def test_rare_words_come_from_the_part_that_is_left_out():
    reply = "Here is a plan. " + "Take the early train to Kochi and book the seats soon. " * 3
    (decisions,) = sift([[("user", "Any plan for the trip?"), ("assistant", reply)]])
    assert decisions[1].how == SHORT
    assert "kochi" in decisions[1].keywords and "plan" not in decisions[1].keywords
