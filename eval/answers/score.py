"""Score the downloaded output of the notebooks: python eval/answers/score.py FOLDER [FOLDER ...] [--write results.json] [--contexts FILE]"""
import argparse
import json
import random
from collections import defaultdict
from math import comb
from pathlib import Path

ORDER = ("usual_1000", "mine_1000", "all_1000", "late_1000", "rule_1000", "memory_1000", "usual_top5", "usual_4000", "all_4000", "rule_4000", "memory_4000")
SAME = ("rule_1000", "all_1000")  # expected to be about equal: at most MARGIN worse
MARGIN = 0.05
TESTS = (("rule_1000", "usual_1000"), ("rule_1000", "usual_top5"))
MORE = (("rule_4000", "all_4000"), ("rule_4000", "usual_4000"), ("all_1000", "usual_1000"), ("rule_1000", "late_1000"), ("rule_1000", "mine_1000"),
        ("rule_1000", "memory_1000"))


def sign_test(better, worse):
    total = better + worse
    return min(1.0, 2 * sum(comb(total, k) for k in range(min(better, worse) + 1)) / 2**total) if total else 1.0


def holm(values):
    order, adjusted, highest = sorted(range(len(values)), key=values.__getitem__), [0.0] * len(values), 0.0
    for rank, index in enumerate(order):
        highest = max(highest, min(1.0, values[index] * (len(values) - rank)))
        adjusted[index] = highest
    return adjusted


def interval(differences, rounds=10_000):
    pick = random.Random(0).choices
    means = sorted(sum(pick(differences, k=len(differences))) / len(differences) for _ in range(rounds))
    return means[int(rounds * 0.025)], means[int(rounds * 0.975)]


def compare(correct, first, second):
    pairs = [(row[first], row[second]) for row in correct.values()]
    better, worse = sum(a > b for a, b in pairs), sum(a < b for a, b in pairs)
    return {"first": first, "second": second, "better": better, "worse": worse, "p": sign_test(better, worse),
            "difference": (better - worse) / len(pairs), "interval": interval([a - b for a, b in pairs])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="+")
    parser.add_argument("--write", type=Path)
    parser.add_argument("--contexts", type=Path, help="the prompts to score, if some were answered in an earlier run")
    args = parser.parse_args()
    read = lambda path: [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    answers = {(row["qid"], row["ids"][0]): row for folder in args.folder
               for path in sorted(folder.glob("answers_[0-9].jsonl")) for row in read(path)}
    correct, tokens = defaultdict(dict), defaultdict(list)
    for row in (row for path in ([args.contexts] if args.contexts else [folder / "contexts.jsonl" for folder in args.folder]) for row in read(path)):
        answer = answers[row["qid"], row["ids"][0]]
        if answer["answer"] == "[OOM]":
            raise SystemExit(f"{row['qid']} {row['arm']}: the reader ran out of memory")
        correct[row["qid"]][row["arm"]] = bool(answer["correct"])
        tokens[row["arm"]].append(-(-len(row["text"]) // 4))
    arms = [arm for arm in ORDER if arm in tokens]
    assert all(set(row) == set(arms) for row in correct.values()), "every question needs every arm"
    print(f"{len(correct)} questions, {len(answers)} different prompts")
    print(f"{'arm':12} {'correct':>8} {'tokens':>7}")
    for arm in arms:
        print(f"{arm:12} {sum(row[arm] for row in correct.values()) / len(correct):>8.1%} {sum(tokens[arm]) / len(tokens[arm]):>7.0f}")
    tests = [compare(correct, *pair) for pair in TESTS]
    for test, adjusted in zip(tests, holm([test["p"] for test in tests])):
        test["holm"] = adjusted
    more = [compare(correct, *pair) for pair in MORE]
    same = compare(correct, *SAME)
    verdict = "yes" if same["interval"][0] > -MARGIN else "not shown"
    print(f"\nPlanned: is the rule at most {MARGIN:.0%} worse than storing everything? {verdict}")
    for title, rows in (("", [same]), ("Planned tests", tests), ("To explain them (not corrected)", more)):
        if title:
            print(f"\n{title}")
        for row in rows:
            low, high = row["interval"]
            print(f"{row['first']:>10} against {row['second']:12} {row['difference']:+6.1%} [{low:+.1%}, {high:+.1%}]  "
                  f"{row['better']} better, {row['worse']} worse, p = {row['p']:.3g}" + (f", Holm {row['holm']:.3g}" if "holm" in row else ""))
    if args.write:
        args.write.write_text(json.dumps({"same": same, "tests": tests, "more": more, "tokens": {arm: sum(tokens[arm]) / len(tokens[arm]) for arm in arms},
                                          "questions": {qid: {arm: int(row[arm]) for arm in arms} for qid, row in sorted(correct.items())}}, indent=1) + "\n")


if __name__ == "__main__":
    main()
