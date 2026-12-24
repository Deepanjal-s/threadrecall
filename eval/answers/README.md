# Do the answers stay correct with a short memory?

`eval/what_to_store.mjs` measures whether the needed messages are in the prompt. This test asks a model the same 359
questions and checks its answers. The plan below was committed before the first run.

## Plan (24 December 2026)

Reader and judge are Qwen3-4B-Instruct-2507 with the prompts of the earlier runs, so the numbers can be compared with
the tables in [eval/README.md](../README.md). Every arm uses the same search (`web/src/core.js`).

| Arm | What is stored | What goes into the prompt |
|---|---|---|
| `all` | every message in full | the best entries, in full |
| `rule` | what the storing rule keeps | the best entries as stored; full replies if the question asks for the AI's words |
| `memory` | what the storing rule keeps | the best entries as stored |
| `late` | every message in full | the entries that the full text finds, shortened when the prompt is written |
| `all_top5` | every message in full | the five best entries, whatever their size |

`all`, `rule`, `memory` and `late` run with 1,000 and 4,000 tokens for the chats.

Predictions:

1. With 1,000 tokens, `rule` answers more questions correctly than `all`.
2. With 4,000 tokens, `rule` and `all` do not differ clearly.
3. With 1,000 tokens, `rule` is not clearly worse than `all_top5`, which needs about 2,600 tokens.

Each comparison is a sign test on the questions where only one arm is right (two-sided), corrected for three tests with
Holm's method. "Clearly" means p < 0.05 after the correction. For 2 and 3 the 95% interval of the difference is reported
too, because a missing difference is no proof that both are equal. `memory` and `late` explain where a difference comes
from and are not part of the three tests.

Known limits: one small reader that also acts as judge, one dataset, and mostly questions about what the person said.

## Run it

```sh
node eval/answers/spec.mjs longmemeval_s_cleaned.json spec.json
python eval/answers/build_kernel.py spec.json LAB/kaggle/answer-accuracy/build_kernel.py kernel KAGGLE_USER
```

`build_kernel.py` takes the reader and the judge from the earlier experiment without changes.
