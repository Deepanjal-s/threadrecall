"""Decide what is worth storing of a chat.

The same rules as web/src/core.js. tests/data/sift.json holds examples that both must answer alike.
"""
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

# Vowel signs and accents belong to the word they stand in. Python's \w leaves them out.
_MARKS = "".join(
    chr(code) for code in (*range(0x300, 0x2000), *range(0x20D0, 0x2100), *range(0xA800, 0xAC00))
    if unicodedata.category(chr(code)).startswith("M")
)
_WORD = re.compile(rf"(?:[^\W_]|[{_MARKS}])+")
_FIRST_PERSON = re.compile(
    r"(?<![^\W_])(?:i|i['’]m|i['’]ve|i['’]d|i['’]ll|my|me|mine|we|we['’]re|we['’]ve|our|us|myself|mera|meri|mere|mujhe"
    r"|mujhko|hum|hamara|hamari|hamare|humein|मैं|मेरा|मेरी|मेरे|मुझे|हम|हमारा|हमारी|हमारे)"
    rf"(?![^\W_]|[{_MARKS}])", re.I)
# Here "me" or "I" only makes a request. What is left after taking these out is about the person.
_REQUEST = re.compile(
    r"\b(?:(?:can|could|would|will) (?:you|u)(?: please)? \w+ (?:me|us)"
    r"|(?:please )?(?:help|give|tell|show|write|send|explain to|teach|provide|suggest|let|find|make|create|generate"
    r"|recommend|get) (?:me|us)"
    r"|i (?:want|need|would like|['’]d like) you to|i(?: would|['’]d) like (?:to know|to ask|some)|i want to know"
    r"|(?:can|could|may|should|do|must|will|would) (?:i|we)|how (?:can|do|should|to|would|could) (?:i|we)"
    r"|(?:what|which|where|when|why|if) (?:\w+ )?(?:i|we)|act as (?:my|a)|you are my"
    r"|my (?:first|next) (?:request|question|prompt|sentence|command|suggestion request))\b", re.I | re.A)
_EMPTY = frozenset(
    "ok okay k kk yes yeah yep yup no nope sure thanks thank you u thx ty great good nice cool perfect awesome wow hi "
    "hello hey continue go on ahead more next again done please pls plz so much very a lot that s it is the this got "
    "understood right correct exactly bye lol haha hmm welcome re".split())
_COMMON = frozenset(
    "a an the of to in on at for and or but is are was were be it its that this with as by from do does did has have had "
    "what which who when where how why can could would will about there they he she not no so if any some you your i my "
    "me we".split())
_LIST_ITEM = re.compile(r"(?:[-*•]|\d+[.)])\s+(.*)", re.A)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_SUFFIXES = ("ingly", "edly", "ing", "ed", "es", "s", "ly")

FULL, SHORT, SKIP = "full", "short", "skip"


@dataclass(frozen=True)
class Decision:
    """how is full, short or skip. keywords are rare words of the part that is left out, for the search only."""
    how: str
    why: str
    kept: str
    keywords: tuple[str, ...] = field(default=())


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _count(text: str) -> int:
    return len(_WORD.findall(text))


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[:-len(suffix)]
    return word


def _head(text: str, limit: int) -> str:
    """The first words of a text, with the spaces between them as they were."""
    for number, match in enumerate(re.finditer(r"\S+", text), 1):
        if number == limit:
            return text[:match.end()] if text[match.end():].strip() else text
    return text


def _is_small_talk(text: str) -> bool:
    if len(text) > 90:
        return False
    words = _words(text)
    return bool(words) and all(word in _EMPTY for word in words)


def _is_personal(text: str) -> bool:
    return bool(_FIRST_PERSON.search(_REQUEST.sub(" ", text)))


def _looks_english(text: str) -> bool:
    words = _words(text)
    return not words or sum(word in _COMMON for word in words) / len(words) >= 0.15


def outline(text: str, item: int = 6) -> str:
    """The first sentence, then the first words of every list item and heading. Code is left out."""
    lines, first, code = [], True, False
    for line in map(str.strip, text.split("\n")):
        if line.startswith("```"):
            code = not code
        elif line and not code:
            listed = _LIST_ITEM.match(line)
            if listed:
                lines.append(_head(listed[1], item))
            elif first:
                lines.append(_SENTENCE_END.split(line)[0])
                first = False
            elif line.endswith(":") or line.startswith("#"):
                lines.append(_head(line, item))
    return _head("\n".join(lines), min(60, max(15, math.ceil(_count(text) * 0.35))))


def decide(role: str, text: str, before: str = "") -> Decision:
    """Decide for one message. before is the message of the user that this one answers."""
    if _is_small_talk(text) or (role != "user" and before and _is_small_talk(before) and _count(text) <= 25):
        return Decision(SKIP, "small talk", "")
    if role == "user":
        mine = _is_personal(text) or not _looks_english(text)
        kept = _head(text, 400 if mine else 25)
        if len(kept) >= len(text):
            return Decision(FULL, "about the person" if mine else "short", text)
        return Decision(SHORT, "about the person" if mine else "general question", kept)
    kept = outline(text) or _head(text, 25)
    if len(kept) >= len(text):
        return Decision(FULL, "short", text)
    return Decision(SHORT, "long reply", kept)


def sift(chats: Sequence[Sequence[tuple[str, str]]]) -> list[list[Decision]]:
    """Decide for every (role, text) message. All chats together tell which words are rare."""
    bags = [[_words(text) for _, text in chat] for chat in chats]
    seen_in = Counter(word for chat in bags for words in chat for word in set(words))
    result = []
    for chat, chat_words in zip(chats, bags, strict=True):
        decisions, said = [], set()
        for number, ((role, text), words) in enumerate(zip(chat, chat_words, strict=True)):
            if role == "user" and text in said:
                decisions.append(Decision(SKIP, "said before", ""))
                continue
            before = chat[number - 1] if number else ("", "")
            decision = decide(role, text, before[1] if before[0] == "user" else "")
            if decision.how == SHORT:
                stored = {_stem(word) for word in _words(decision.kept)}
                rare = sorted(
                    {word for word in words if len(word) > 2 and _stem(word) not in stored},
                    key=lambda word: (seen_in[word], -len(word), word))
                limit = min(25, math.ceil((len(words) - _count(decision.kept)) / 4))
                decision = Decision(decision.how, decision.why, decision.kept, tuple(rare[:limit]))
            decisions.append(decision)
            if role == "user":
                said.add(text)
        result.append(decisions)
    return result
