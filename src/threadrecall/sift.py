"""Decide what is worth storing of a chat.

The same rules as web/src/core.js. tests/data/sift.json holds examples that both must answer alike.
"""
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

# What the person writes is stored up to this many words, a short reply too, and a long reply as an outline.
_PERSON_WORDS, _REPLY_WORDS, _ITEM_WORDS, _OUTLINE_WORDS, _KEYWORDS = 400, 25, 6, 60, 25
# A short answer is stored with the question of the AI: "yes" alone says nothing.
_ANSWER_WORDS = 10

# Vowel signs and accents belong to the word they stand in. Python's \w leaves them out.
_MARKS = "".join(
    chr(code) for code in (*range(0x300, 0x2000), *range(0xA800, 0xAC00)) if unicodedata.category(chr(code))[0] == "M")
_WORD = re.compile(rf"[^\W_](?:[^\W_]|[{_MARKS}])*")
_POLITE = frozenset(
    "thanks thank thx ty hi hello hey bye ok okay k kk great nice cool perfect awesome wow lol haha hmm welcome got "
    "understood".split())
_ORDER = frozenset("yes yeah yep yup no nope sure continue go on ahead more next again please pls plz".split())
_SMALL_TALK = _POLITE | _ORDER | frozenset(
    "you u good so much very a lot that s it is the this right correct exactly done re".split())
# A question of the AI that offers something or only keeps the chat going. A yes to it says nothing about the person.
_GO_ON = (
    r"to (?:see|know|hear|try|start|begin|continue|proceed|explore|dive|read|add|discuss|talk|practi[cs]e|look"
    r"|keep going|move on|do (?:it|this|that)|go (?:on|over|through|deeper|further)|learn (?:more|how|about))")
_OFFER = re.compile(
    r"^[\"“”']|\b(?:shall|should|can|could|may|might|did|do|have|am) (?:i|we)\b(?! (?:call you|ask|know)\b)"
    r"|\b(?:if|rather) i\b|\b(?:like|want|need|prefer|let) (?:me|us)\b|\bhow about (?:i|we|an?|some)\b"
    r"|\bwould (?:it|this|that|an?) (?:\w+ )*(?:help|helpful|useful)\b"
    r"|\b(?:is there (?:any|some)thing|anything else|any (?:\w+ )?questions|(?:that|this|it) sound|sounds? good"
    r"|make sense)\b"
    rf"|\bready(?: to go)?\?|\bready (?:{_GO_ON}|for (?:the next|more|another|part|step))\b"
    # "Which one would you like?" asks for a fact
    r"|^(?!.*\b(?:what|which|who|where|when|how)\b[^,]*\b(?:would you like|do you want)\b)"
    r".*(?:\bwould you (?:\w+ )?like\b|\bwould you be interested\b|(?:\bdo you (?:\w+ )?|^|[,;:] |\bor )"
    r"(?:want (?:an?|the|this|that|it|these|some|any|more|another|help|examples|details|tips|ideas"
    rf"|{_GO_ON})|need (?:more|another|help))\b)", re.I | re.A)
# An offer without a question mark. After "Do you smoke? I can make a plan." a yes can mean the plan.
_OFFER_AFTER = re.compile(
    r"\b(?:i|we)(?: can| could| will| would|[’']ll|[’']d)\b|\blet me\b|\bif you(?:[’']d| would)? (?:like|want"
    r"|wish|prefer)\b|\bwant me\b|\bwould you like\b", re.I | re.A)
# "If not, I can ..." depends on the answer, so a plain yes still belongs to the question. "Yes please" does not.
_CONDITION = re.compile(r"^if (?!you(?:[’']d| would)? (?:like|want|wish|prefer)\b)", re.I | re.A)
_YES_OR_NO = re.compile(r"^(?:yes|yeah|yep|yup|no|nope|sure|ok|okay|please|pls|plz)\b", re.I | re.A)
_AGREES = re.compile(r"\b(?:please|pls|plz|sure|ok|okay)\b", re.I | re.A)
# "Continue" and "next" ask for more and answer nothing.
_REQUEST = re.compile(
    r"^(?:please|pls|plz)\W*$|^(?:(?:yes|yeah|yep|yup|no|nope|sure|ok|okay|please|pls|plz|and"
    r"|now)\W+)*(?:(?:continue|proceed|carry on|keep going|go ahead|(?:tell|show|give) me|explain)\b"
    r"|(?:next(?: (?:one|question|step|part|topic|page|section|point))?|(?:some |once |one )?more(?: (?:details"
    r"|examples|info|information))?|again|go (?:on|for it)|do (?:it|that|so))"
    r"\W*(?:please|pls|plz|thanks|thank you)?\W*$)", re.I | re.A)
_IF_LINE = re.compile(r"if\b(?!.*\?)", re.I | re.A)
_QUESTION_MARK = re.compile(r"[?？؟]")
_LIST_ITEM = re.compile(r"^(?:[-*•]|[0-9]+[.)])\s+(.*)")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_SUFFIXES = ("ingly", "edly", "ing", "ed", "es", "s", "ly")

FULL, SHORT, SKIP = "full", "short", "skip"


@dataclass(frozen=True)
class Decision:
    """how is full, short or skip. kept is what is stored, a short answer together with its question.

    keywords are rare words of the part that is left out, for the search only.
    """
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
    """The first words of a text, with the spaces between them as they were and a mark where it was cut."""
    for number, match in enumerate(re.finditer(r"\S+", text), 1):
        if number == limit:
            return f"{text[:match.end()]}…" if text[match.end():].strip() else text
    return text


def _is_small_talk(text: str) -> bool:
    if len(text) > 90:
        return False
    words = _words(text)
    return bool(words) and all(word in _SMALL_TALK for word in words)


def _is_polite(text: str) -> bool:
    """"Thanks!" or "ok", but not "yes" or "continue": the reply to those can hold something new."""
    words = _words(text)
    return _is_small_talk(text) and not _POLITE.isdisjoint(words) and _ORDER.isdisjoint(words)


def _questions(reply: str, answer: str) -> str:
    """The last question of a reply and up to two before it, if a short answer can only belong to them."""
    if _REQUEST.search(answer):
        return ""
    lines = [_LIST_ITEM.sub(r"\1", line) for line in re.split(r"\s*\n\s*", reply.strip())]
    start, counted = len(lines), 0
    while start and counted < 3:  # the last three lines, and "If yes, ..." does not count
        start -= 1
        counted += not _IF_LINE.match(lines[start])
    asked, after = [], []
    for part in reversed([part for line in lines[start:] for part in _SENTENCE_END.split(line)]):
        if not _QUESTION_MARK.search(part):
            if not asked:
                after.append(part)
        elif len(asked) == 3 or not part.endswith("?") or _count(part) > 30 or _OFFER.search(part):
            break  # what stands before this question is not what the person answers
        else:
            asked.insert(0, part)
    if _YES_OR_NO.search(answer) and any(
            _OFFER_AFTER.search(part) and (_AGREES.search(answer) or not _CONDITION.search(part)) for part in after):
        return ""
    return " ".join(asked)


def outline(text: str) -> str:
    """The first sentence, then the first words of every list item, heading and piece of code."""
    lines, first, in_code, code_seen = [], True, False, False
    for line in map(str.strip, text.split("\n")):
        if line.startswith("```"):
            in_code, code_seen = not in_code, False
        elif line and in_code:
            if not code_seen:
                lines.append(_head(line, _ITEM_WORDS))
            code_seen = True
        elif line:
            listed = _LIST_ITEM.match(line)
            if listed:
                lines.append(_head(listed[1], _ITEM_WORDS))
            elif first:
                lines.append(_SENTENCE_END.split(line)[0])
                first = False
            elif line.endswith(":") or line.startswith("#"):
                lines.append(_head(line, _ITEM_WORDS))
    short = _head("\n".join(lines), min(_OUTLINE_WORDS, max(_REPLY_WORDS, math.ceil(_count(text) * 0.35))))
    return short[:-1] if short.endswith("……") else short


def decide(role: str, text: str, before: tuple[str, str] | None = None) -> Decision:
    """Decide for one message. before is the (role, text) message before it."""
    role_before, text_before = before or ("", "")
    if role == "user":
        if role_before not in ("", "user") and _count(text) <= _ANSWER_WORDS and not text.endswith("?") \
                and not _is_polite(text):
            questions = _questions(text_before, text)
            if questions:
                return Decision(FULL, "short answer", f"({questions}) {text}")
        if _is_small_talk(text):
            return Decision(SKIP, "small talk", "")
        kept = _head(text, _PERSON_WORDS)
        return Decision(FULL if kept == text else SHORT, "from the person", kept)
    if _count(text) <= _REPLY_WORDS:
        if _is_polite(text_before) if role_before == "user" else _is_small_talk(text):
            return Decision(SKIP, "small talk", "")
        return Decision(FULL, "short reply", text)
    kept = outline(text) or _head(text, _REPLY_WORDS)
    if len(kept) >= len(text):
        return Decision(FULL, "short reply", text)
    return Decision(SHORT, "long reply", kept)


def sift(chats: Sequence[Sequence[tuple[str, str]]]) -> list[list[Decision]]:
    """Decide for every (role, text) message. All chats together tell which words are rare."""
    bags = [[_words(text) for _, text in chat] for chat in chats]
    seen_in = Counter(word for chat in bags for words in chat for word in set(words))
    result = []
    for chat, chat_words in zip(chats, bags, strict=True):
        decisions, said = [], set()
        for number, ((role, text), words) in enumerate(zip(chat, chat_words, strict=True)):
            decision = decide(role, text, chat[number - 1] if number else None)
            if role == "user" and decision.how != SKIP:
                line = decision.kept if decision.why == "short answer" else text  # "yes" can answer two questions
                if line in said:
                    decision = Decision(SKIP, "said before", "")
                said.add(line)
            if decision.how == SHORT:
                stored = {_stem(word) for word in _words(decision.kept)}
                rare = sorted(
                    {word for word in words if len(word) > 2 and _stem(word) not in stored},
                    key=lambda word: (seen_in[word], -len(word), word))
                limit = min(_KEYWORDS, math.ceil((len(words) - _count(decision.kept)) / 4))
                decision = Decision(decision.how, decision.why, decision.kept, tuple(rare[:limit]))
            decisions.append(decision)
        result.append(decisions)
    return result
