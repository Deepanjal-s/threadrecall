"""Replay the first 60 LongMemEval_s questions and print the measured table."""

import argparse
import json
from contextlib import closing
from pathlib import Path
from statistics import mean

from integrations.mrb_adapter import ThreadrecallAdapter
from threadrecall import NoopReranker
from memory_recall_bench.adapters import BUILTIN
from memory_recall_bench.datasets import load_longmemeval
from memory_recall_bench.runner import replay


BUDGETS = (4000, 8000)
TOP_K = (3, 5, 10, None)
METRICS = ("any_evidence", "all_evidence")
BASELINE = "recent+bm25"
N_QUESTIONS = 60
HERE = Path(__file__).resolve().parent
DEFAULT_DATASET = (
    HERE.parents[2] / "kaggle/longmemeval-full/data/longmemeval_s_cleaned.json"
)


def measure(adapter, conversations, budget):
    questions = []
    for conv in conversations:
        _, ids, tokens, any_evidence, all_evidence = replay(adapter, conv, budget)
        questions.append({
            "question_id": conv.id,
            "any_evidence": any_evidence,
            "all_evidence": all_evidence,
            "messages": len(set(ids)),
            "tokens": tokens,
        })
    return questions


def summarize(arm, budget, questions, reference=None):
    row = {
        "arm": arm,
        "budget": budget,
        **{metric: mean(q[metric] for q in questions) for metric in METRICS},
        "mean_messages": mean(q["messages"] for q in questions),
        "mean_tokens": mean(q["tokens"] for q in questions),
        "questions": questions,
    }
    if reference is not None:
        pairs = [(q, reference[q["question_id"]]) for q in questions]
        row["paired_vs_recent_bm25"] = {
            metric: {
                "fixed": sum(q[metric] and not ref[metric] for q, ref in pairs),
                "broken": sum(ref[metric] and not q[metric] for q, ref in pairs),
            }
            for metric in METRICS
        }
    return row


def markdown_table(rows):
    lines = [
        "| Budget | Arm | Any-evidence recall | All-evidence recall | Mean messages | Mean tokens | Any fixed / broken | All fixed / broken |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        paired = row.get("paired_vs_recent_bm25", {})
        changes = [
            f"{paired[m]['fixed']} / {paired[m]['broken']}" if m in paired else "—"
            for m in METRICS
        ]
        lines.append(
            f"| {row['budget']:,} | {row['arm']} | "
            f"{row['any_evidence']:.1%} | {row['all_evidence']:.1%} | "
            f"{row['mean_messages']:.2f} | {row['mean_tokens']:.2f} | "
            f"{changes[0]} | {changes[1]} |"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    conversations = load_longmemeval(args.dataset, limit=N_QUESTIONS)
    if len({conv.id for conv in conversations}) != N_QUESTIONS:
        raise ValueError(f"Expected {N_QUESTIONS} distinct evidence-bearing questions")
    # No conversation can return more ranked hits than its message count.
    uncapped = max(len(conv.messages) for conv in conversations)
    rows = []
    for budget in BUDGETS:
        baseline = measure(BUILTIN[BASELINE](), conversations, budget)
        rows.append(summarize(BASELINE, budget, baseline))
        reference = {q["question_id"]: q for q in baseline}
        for k in TOP_K:
            label = f"threadrecall k={k}" if k is not None else "threadrecall all-that-fits"
            with closing(ThreadrecallAdapter(
                k=k if k is not None else uncapped,
                candidates=30 if k is not None else uncapped,
                user_boost=0.0,
                reranker=NoopReranker(),
            )) as adapter:
                questions = measure(adapter, conversations, budget)
            rows.append(summarize(label, budget, questions, reference))

    output = {
        "dataset": args.dataset.name,
        "n_questions": N_QUESTIONS,
        "budgets": BUDGETS,
        "threadrecall_reranker": "NoopReranker",
        "threadrecall_user_boost": 0.0,
        "threadrecall_finite_k_candidates": 30,
        "arms": rows,
    }
    (HERE / "results_60q.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf-8"
    )
    print(markdown_table(rows))


if __name__ == "__main__":
    main()
