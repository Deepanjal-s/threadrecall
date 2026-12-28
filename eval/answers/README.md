# Do the answers stay correct with a short memory?

`eval/what_to_store.mjs` measures whether the needed messages are in the prompt. This test asks a model the same 359
questions and checks its answers. The plan below was committed before the first run.

## Result (28 December 2026)

| Arm | Correct answers | Tokens for the chats | About the AI's words | All others |
|---|---:|---:|---:|---:|
| `usual`, 1,000 | 53.2% | 1,000 | 35 of 37 | 156 of 322 |
| `mine`, 1,000 | 59.3% | 698 | 14 | 199 |
| `all`, 1,000 | 67.4% | 939 | 35 | 207 |
| `late`, 1,000 | 64.6% | 933 | | |
| **`rule`, 1,000** | **66.6%** | 909 | 35 | 204 |
| **`memory`, 1,000** | **62.1%** | 880 | 19 | 204 |
| `usual_top5` | 64.1% | 2,646 | 36 | 194 |
| `usual`, 4,000 | 63.5% | 3,471 | | |
| `all`, 4,000 | 66.9% | 3,424 | 36 | 204 |
| `rule`, 4,000 | 68.2% | 1,925 | 37 | 208 |
| `memory`, 4,000 | 63.0% | 1,800 | 18 | 208 |

1. **Shown:** with 1,000 tokens, `rule` is about as good as `all`: -0.8 points, 95% interval -4.2 to +2.8.
2. **Shown:** with 1,000 tokens, `rule` is better than `usual`: +13.4 points (68 questions better, 20 worse, p < 0.001).
   Most of this comes from the order in the prompt and not from storing less, because `all` gains as much.
3. **As predicted:** `rule` is not clearly worse than `usual_top5`, which needs almost three times the space. It is 2.5
   points better, but that is not significant (37 better, 28 worse, p = 0.32).

Without the export at hand (`memory`, compared after the fact) the rule is 5.3 points below `all` (17 better, 36 worse,
p = 0.013). The gap is in the 37 questions about the AI's own words, 19 against 35. On the 322 others it is 204 against 207.

The table was measured with an earlier version of the rule and of the way the prompt is filled: with the version of
28 December 2026, 5 of the 359 prompts of `rule` with 1,000 tokens are different, and 82 of those of `all`.

## Plan (24 December 2026)

Reader and judge are Qwen3-4B-Instruct-2507 with the prompts of the earlier runs, so the numbers can be compared with
the tables in [eval/README.md](../README.md). Every arm uses the same search (`web/src/core.js`).

| Arm | What is stored | What goes into the prompt |
|---|---|---|
| `usual` | every message in full | the best entries with their full replies, the last one is cut to fit |
| `all` | every message in full | filled like the page does it: the best match, then the person's messages, then the replies |
| `rule` | what the storing rule keeps | filled like the page does it; original replies if the question asks for the AI's words |
| `memory` | what the storing rule keeps | the same without original replies (the export is not at hand) |
| `mine` | every message in full | only the person's messages |
| `late` | every message in full | everything is searched, replies are shortened when the prompt is written |
| `usual_top5` | every message in full | the five best entries, whatever their size (about 2,600 tokens) |

`usual`, `all`, `rule` and `memory` run with 1,000 and 4,000 tokens for the chats, `mine` and `late` with 1,000.

Predictions:

1. With 1,000 tokens, `rule` is about as good as `all`, although it stores 35% of the text. This counts as shown if the
   lower end of the 95% interval of the difference is above -5 points.
2. With 1,000 tokens, `rule` answers more questions correctly than `usual`.
3. With 1,000 tokens, `rule` is not clearly worse than `usual_top5`, which needs more than twice the space.

2 and 3 are sign tests on the questions where only one arm is right (two-sided), corrected for two tests with Holm's
method. "Clearly" means p < 0.05 after the correction. All other comparisons only explain where a difference comes from.

An earlier version of this plan compared the rule with "all text, stop at the first entry that does not fit". That was
unfair, because one long reply then ends the prompt. It was replaced before the full run. A trial with 8 of the 359
questions had run with the earlier arms to see that the notebook works.

A second change came while the first notebooks were running and before any of their answers were read: a review found
that the storing rule lost some facts, so the rule was simplified (all that the person writes is stored, see
[eval/README.md](../README.md)). Every prompt that this changed was answered again. The table shows the final rule. Arms,
predictions and tests stayed the same.

Known limits: one small reader that also acts as judge, one dataset, and mostly questions about what the person said.

## Run it

```sh
node eval/answers/spec.mjs longmemeval_s_cleaned.json spec.json
python eval/answers/build_kernel.py spec.json LAB/kaggle/answer-accuracy/build_kernel.py kernel KAGGLE_USER
python eval/answers/score.py OUTPUT_FOLDER
```

Results per question: [results.json](results.json).

`build_kernel.py` takes the reader and the judge from the earlier experiment without changes.
