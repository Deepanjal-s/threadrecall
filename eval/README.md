# C13 LongMemEval_s retrieval

The project was called leanmem at the time of the runs documented here.

The run used the first 60 questions in `longmemeval_s_cleaned.json` and memory-recall-bench's strict replay and token estimates. Any-evidence recall requires one labeled message. All-evidence recall requires one labeled message from each evidence session. Fixed and broken count baseline misses recovered and baseline hits lost, respectively, on the same questions at the same budget.

| Budget | Arm | Any-evidence recall | All-evidence recall | Mean messages | Mean tokens | Any fixed / broken | All fixed / broken |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,000 | recent+bm25 | 95.0% | 95.0% | 16.55 | 3881.30 | — | — |
| 4,000 | threadrecall k=3 | 91.7% | 91.7% | 4.90 | 1441.88 | 0 / 2 | 0 / 2 |
| 4,000 | threadrecall k=5 | 93.3% | 93.3% | 8.02 | 2266.63 | 0 / 1 | 0 / 1 |
| 4,000 | threadrecall k=10 | 95.0% | 95.0% | 13.45 | 3644.03 | 0 / 0 | 0 / 0 |
| 4,000 | threadrecall all-that-fits | 95.0% | 95.0% | 16.97 | 3984.52 | 0 / 0 | 0 / 0 |
| 8,000 | recent+bm25 | 98.3% | 98.3% | 30.73 | 7794.87 | — | — |
| 8,000 | threadrecall k=3 | 91.7% | 91.7% | 4.90 | 1441.88 | 0 / 4 | 0 / 4 |
| 8,000 | threadrecall k=5 | 93.3% | 93.3% | 8.05 | 2270.65 | 0 / 3 | 0 / 3 |
| 8,000 | threadrecall k=10 | 96.7% | 96.7% | 16.60 | 4646.13 | 0 / 1 | 0 / 1 |
| 8,000 | threadrecall all-that-fits | 98.3% | 98.3% | 32.52 | 7980.12 | 0 / 0 | 0 / 0 |

This 60-question slice measures retrieval recall only. It does not measure answer accuracy. Threadrecall used BM25 with `NoopReranker` and zero role boost. The table used the earlier hit cap, which limited ranked hits before reply pairing and deduplication. The current code caps distinct exchanges, so finite-`k` results can differ from the published rows. All-that-fits considers every positive BM25 hit and skips exchanges that exceed the remaining budget. The reference uses the bench's default recent window and reply pairing.

Run from the threadrecall root with the sibling bench checkout. This run used threadrecall `4a4ffe8` and memory-recall-bench `0972911`.

```powershell
$env:PYTHONPATH = '.;src;../memory-recall-bench/src'
python -B eval/run_bench.py
```

The script prints the table and writes per-question results and aggregates to [results_60q.json](results_60q.json).

## Full run with the re-ranker (2026-11-29): all 479 LongMemEval_s evidence questions, 8k budget

Kaggle CPU, `cross-encoder/ms-marco-MiniLM-L-6-v2` (kernel built by lab `kaggle/leanmem-eval/`).

| Arm | Any-evidence recall | All-evidence recall | Mean messages | Mean tokens | All fixed/broken vs k=5 |
|---|---:|---:|---:|---:|---:|
| k=5 exchanges | 92.3% | 77.9% | 10.0 | 2,867 | |
| k=10 | 94.2% | 83.5% | 19.9 | 5,783 | 27/0 |
| margin 6 (cap 20) | 92.5% | 73.9% | 8.4 | 2,381 | 14/33 |
| k=5, BM25 only | 84.1% | 66.6% | 10.0 | 2,810 | 11/65 |

- The re-ranker is worth about 11 points of all-evidence recall at k=5.
- The score margin uses fewer messages than k=5 and keeps less of the evidence. In the benchmark experiment
  the cut answered better despite similar recall loss; see the accuracy table below.
- k here counts exchanges, so k=5 is about 10 messages (the benchmark's "top 5 hits" averaged 8.3).

## Answer accuracy (2026-11-29): same contexts, Qwen3-4B-Instruct-2507 reader and judge, all 479

| Arm | Accuracy | All-evidence recall | Mean messages | vs k=5 (fixed/broken, sign test) |
|---|---:|---:|---:|---|
| margin 6 (cap 20) | **69.5%** | 73.9% | 8.4 | 42/22, p=0.017 |
| k=10 | 66.0% | 83.5% | 19.9 | 38/35, p=0.82 |
| k=5 | 65.3% | 77.9% | 10.0 | |
| k=5, BM25 only | 59.7% | 66.6% | 10.0 | 28/55, p=0.004 |

The score margin answers best while sending the fewest messages. One reader model, one dataset; three
comparisons against k=5, unadjusted.

## Hybrid candidates (bge-small + BM25), same re-ranker, all 479 (2026-11-29)

| Arm | Any-evidence recall | All-evidence recall | Mean messages | Mean tokens | All fixed/broken vs BM25 k=5 |
|---|---:|---:|---:|---:|---:|
| BM25 candidates, k=5 | 92.3% | 77.9% | 10.0 | 2,867 | |
| hybrid, k=5 | 95.6% | 83.3% | 10.0 | 2,851 | 27/1 |
| hybrid, k=10 | 97.5% | 91.4% | 19.9 | 5,598 | 65/0 |
| hybrid, margin 6 | 95.6% | 78.7% | 9.1 | 2,519 | 37/33 |

Cost: embedding the histories took about 22,500 s on Kaggle CPU (183,823 messages, ~8 per second).
That is a one-time cost per message, but it is slow for a laptop backfill.

### Hybrid answer accuracy (same Qwen3-4B reader and judge, all 479)

| Arm | Accuracy | All-evidence recall | Mean messages | vs BM25 k=5 (fixed/broken, sign test) |
|---|---:|---:|---:|---|
| BM25 candidates, k=5 | 65.3% | 77.9% | 10.0 | |
| hybrid, k=5 | 67.8% | 83.3% | 10.0 | 23/11, p=0.058 |
| hybrid, k=10 | 66.4% | 91.4% | 19.9 | 45/40, p=0.67 |
| hybrid, margin 6 | 69.1% | 78.7% | 9.1 | 49/31, p=0.057 |

None of the three gains over the default clears p<0.05. Hybrid margin 6 (69.1%) is no higher than BM25
margin 6 (69.5%, previous run; not paired-tested), so these runs give no reason to turn dense candidates on
by default. Hybrid k=10 has the highest recall here but not the highest accuracy.

## What to store: a third of the text, 359 questions (2026-12-24)

Most of a chat history is long replies. The storing rule (`src/threadrecall/sift.py`, the same in `web/src/core.js`) keeps
what the person says about themselves up to 400 words, 25 words of general questions and an outline of long replies, and
skips small talk. Its settings were chosen with 120 LongMemEval_s questions ([list](what_to_store_practice.json)). All
numbers here come from the 359 other questions with evidence, about 490 messages of history each.

**35.0% of the text is stored, and the answer is still in it for 93.6% of the questions.**

An answer counts as found if the prompt holds a needed message of every session that has a part of the answer. If a
message was shortened, at least 80% of the words of the known answer that were in it must still be there.

### With the search of the page

| What is stored, and how the prompt is filled | 500 tokens | 1,000 | 2,000 | 4,000 | About the AI's words, 1,000 |
|---|---:|---:|---:|---:|---:|
| everything; best entries with full replies | 26.7% | 44.8% | 63.0% | 74.7% | 34 of 37 |
| everything; the person's messages first | 72.4% | 83.6% | 86.4% | 89.4% | 34 of 37 |
| the rule; the person's messages first, original replies from the export when asked for | 70.2% | 81.1% | 86.4% | 86.9% | 30 of 37 |
| the rule alone; the person's messages first | 66.9% | 76.6% | 80.8% | 81.1% | 14 of 37 |

- The order in the prompt matters more than the amount that is stored. Long replies fill a small prompt, so the best match
  goes first, then what the person said, then the replies. This order was also chosen with the 120 questions.
- Question by question at 1,000 tokens, the rule with the export at hand is better than everything stored on 8 questions and
  worse on 17.
- Where the rule loses: questions about the exact words of the AI, if the original export is not at hand.

### With the import command

`threadrecall import` and recall by keywords, without a re-ranker. The memory holds only what the rule stores.

| Recall | Everything stored | Tokens | The rule | Tokens | Rule better / worse |
|---|---:|---:|---:|---:|---:|
| 5 exchanges | 66.6% | 2,772 | 60.4% | 711 | 15 / 37 |
| 10 exchanges | 78.6% | 5,594 | 69.9% | 1,422 | 7 / 38 |
| 20 exchanges | 85.2% | 11,120 | 78.8% | 2,839 | 9 / 32 |
| `--tokens 500` | 65.5% | 437 | 57.9% | 435 | 15 / 42 |
| `--tokens 1000` | 78.0% | 889 | 72.4% | 883 | 7 / 27 |
| `--tokens 2000` | 84.4% | 1,809 | 81.3% | 1,785 | 13 / 24 |
| `--tokens 4000` | 88.3% | 3,633 | 86.1% | 3,588 | 11 / 19 |

At 1,000 tokens the 37 questions about the AI's words go from 25 to 12, the 322 others from 255 to 248.

### Limits

- This counts whether the needed messages are in the prompt, not whether a model then answers correctly. The test with a
  model is described in [answers/README.md](answers/README.md).
- One dataset. 90% of its questions are about what the person said or did, which favours storing the person's messages.
- LongMemEval has no chat titles. The page and the import use them in the search; that part is not measured.

```sh
node eval/what_to_store.mjs longmemeval_s_cleaned.json
python eval/what_to_store_import.py longmemeval_s_cleaned.json
```

Both read the cleaned data file of [LongMemEval](https://github.com/xiaowu0162/LongMemEval) and take about a minute.
Results per question of the first: [results_what_to_store.json](results_what_to_store.json).
