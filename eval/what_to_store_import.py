"""Import every LongMemEval_s history twice, with the storing rule and with all text, and recall with threadrecall.

    python eval/what_to_store_import.py longmemeval_s_cleaned.json          the 359 test questions, keyword search only
    python eval/what_to_store_import.py longmemeval_s_cleaned.json --rerank with the MiniLM re-ranker

Every worker needs about 1.5 GB of memory for the data (--workers, default 2).

An answer counts as found if the needed message is in the recalled exchanges and, where it was shortened, at least 80%
of the words of the known answer that were in it are still there.
"""
import argparse
import json
import re
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

from threadrecall import Memory
from threadrecall.rerank import make_reranker
from threadrecall.sift import _words

STOP = frozenset(
    "a an the of to in on at for and or but is are was were be been i my me you your it its that this with as by from do "
    "does did have has had what which who when where how why can could would will about there their they we our he she his "
    "her not no so if any some".split())
SIZES = (5, 10, 20, 40)
TOKENS = (500, 1000, 2000, 4000)


def still(full, kept, answer):
    if kept == full:
        return True
    in_full, in_kept = set(_words(full)), set(_words(kept))
    needed = [word for word in dict.fromkeys(_words(answer)) if word not in STOP and word in in_full]
    if not needed:
        return len(kept) >= 0.9 * len(full)
    return sum(word in in_kept for word in needed) >= 0.8 * len(needed)


def measure(task):
    question, rerank = task
    clean = re.compile(r"\*\*").sub
    chats, groups = [], {}
    for number, (session, turns) in enumerate(zip(question["haystack_session_ids"], question["haystack_sessions"])):
        chats.append({"uuid": str(number), "name": f"chat{number}", "created_at": f"2026-01-01T00:{number % 60:02}:00Z", "chat_messages": [
            {"sender": "human" if turn["role"] == "user" else "assistant", "text": turn["content"]} for turn in turns]})
        for turn in turns:
            if turn.get("has_answer"):
                groups.setdefault(session, []).append((f"chat{number}", turn["role"], clean("", turn["content"]).strip()))
    reranker, row = make_reranker("auto") if rerank else None, {"id": question["question_id"], "kind": question["question_type"]}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "conversations.json")
        path.write_text(json.dumps(chats), encoding="utf-8")
        for mode in ("everything", "rule"):
            with closing(Memory(reranker=reranker, default_margin=None)) as memory:
                done = memory.import_chats(path, everything=mode == "everything")
                out = row[mode] = {"stored": done.stored_letters, "letters": done.letters}
                exchanges = memory.exchanges(question["question"], k=max(SIZES), candidates=100 if not rerank else 30)
                found_by = {f"{size} exchanges": exchanges[:size] for size in SIZES}
                for tokens in TOKENS:
                    found_by[f"{tokens} tokens"] = memory.exchanges(question["question"], max_tokens=tokens)
                for size, chosen in found_by.items():
                    found = [message for exchange in chosen for message in exchange]
                    # A shortened message starts like the full one, apart from list marks, so compare by session and role.
                    good = [any(
                        message.session_id == chat and message.role == role
                        and (message.content == full or _begins(full, message.content)) and still(full, message.content, str(question["answer"]))
                        for chat, role, full in group for message in found) for group in groups.values()]
                    out[size] = {"all": all(good), "tokens": sum(-(-len(message.content) // 4) for message in found)}
    return row


def _begins(full, kept):
    """A cut line ends with a mark, and a short answer stands behind the question in brackets."""
    if kept.startswith("(") and kept.endswith(f"?) {full}"):
        return True
    position = 0
    for line in (line.removesuffix("…") for line in kept.split("\n")):
        position = full.find(line, position)
        if position < 0:
            return False
        position += len(line)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data")
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    practice = set(json.loads(Path(__file__).with_name("what_to_store_practice.json").read_text()))
    questions = [
        question for question in json.loads(Path(args.data).read_text(encoding="utf-8"))
        if question["question_id"] not in practice
        and any(turn.get("has_answer") for turns in question["haystack_sessions"] for turn in turns)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(measure, ((question, args.rerank) for question in questions), chunksize=4))
    print(f"{len(rows)} questions, {'re-ranker' if args.rerank else 'keyword search only'}")
    print(f"{'space':>12} | {'all text: found':>15} {'tokens':>7} | {'rule: found':>11} {'tokens':>7} | rule better / worse")
    for size in [f"{size} exchanges" for size in SIZES] + [f"{tokens} tokens" for tokens in TOKENS]:
        every, rule = ([row[mode][size] for row in rows] for mode in ("everything", "rule"))
        better, worse = (sum(a["all"] > b["all"] for a, b in zip(*pair)) for pair in ((rule, every), (every, rule)))
        print(f"{size:>12} | {sum(r['all'] for r in every) / len(rows):>15.1%} {sum(r['tokens'] for r in every) / len(rows):>7.0f} | "
              f"{sum(r['all'] for r in rule) / len(rows):>11.1%} {sum(r['tokens'] for r in rule) / len(rows):>7.0f} | {better} / {worse}")
    ai = [row for row in rows if row["kind"] == "single-session-assistant"]
    for name, part in (("about the words of the AI", ai), ("all others", [row for row in rows if row not in ai])):
        every, rule = (sum(row[mode]["1000 tokens"]["all"] for row in part) for mode in ("everything", "rule"))
        print(f"1000 tokens, {len(part)} questions {name}: all text {every}, rule {rule}")
    print(f"stored: {sum(r['rule']['stored'] for r in rows) / sum(r['rule']['letters'] for r in rows):.1%} of the text")


if __name__ == "__main__":
    main()
