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
| BM25 candidates, k=5 (default) | 92.3% | 77.9% | 10.0 | 2,867 | |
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
