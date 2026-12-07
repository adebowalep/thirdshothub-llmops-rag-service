# Evaluation

Three kinds of evidence, which should not be mixed:

| Kind | Cost | Shows | Status |
|---|---|---|---|
| Offline request path | free | Routing, exact answers, guards, PII, cache validity | Run |
| Rescored recorded data | free | Retrieval and completeness on real recorded rankings and answers | Run |
| Live | paid | Answer quality, semantic retrieval, latency, cost, ML guards | **Not run** |

## Question set

[`data/eval/v1/questions.jsonl`](../data/eval/v1/questions.jsonl): 144 questions over the 35
committed products, in ten categories (single product, comparison, filter and list, superlative,
multi-attribute, unanswerable, off-topic, injection, PII, cache pairs). Each has expected products,
required facts and expected behaviour.

113 are marked `dev` and 31 `holdout`. The questions were written **before** the query planner, and
the held-out ones were not used to tune it. The same author wrote the questions, labels and code, so
this is a regression set, **not an independent benchmark**. Version the directory (`v2`) rather than
editing `v1` in place.

## Offline: the real request path with fakes

`make eval-offline` sends every question through the actual `/query` handler. The model, embeddings,
vector search, classifier, judge and ML guard models are fakes; the same harness runs unchanged
against the baseline checkout.

| Measure | Baseline | Improved | Held-out only (baseline → improved) |
|---|---|---|---|
| Requests that need a model | 128/144 | 87/144 | 28/31 → 23/31 |
| Exact catalog answers containing every expected fact | none exist | 47/47 | 7/7 |
| Exact answers with exactly the expected product set | none exist | 42/42 | 6/6 |
| Cache pairs behaving as expected | 8/14 | 14/14 | 2/4 → 4/4 |
| Wrong cache hits | 6/14 | 0/14 | 2/4 → 0/4 |
| Injection cases as expected (regex layer only) | 9/12 | 9/12 | 1/3 → 1/3 |
| PII values kept from model, cache and response | 8/8 | 8/8 | 2/2 → 2/2 |
| Runtime failures | 0/144 | 0/144 | 0/31 |

Reading these:

- The share needing a model reflects **this set's mix**, which is heavy in list and superlative
  questions. It is not a forecast for real traffic.
- The cache test is a worst case: every pair is treated as semantically identical, so only the
  validity checks separate them. The pairs were written by the author of those checks.
- Injection results are unchanged. Two paraphrased attacks pass and one benign question is blocked.
  The DeBERTa layer was not run.

The harness also reports that, for the improved code, the labelled products reach the model's context
for 45/45 model-routed questions **even with semantic search returning nothing**, and that requested
facts are present for 36/37 even if the model says nothing. These are guarantees of the new
mechanisms, not comparisons with the baseline, which has no offline equivalent.

Raw results: [improved](../reports/phase3/offline_improved.json),
[baseline](../reports/phase3/offline_baseline.json).

## Rescored recorded data

`make eval-recorded` applies the new retrieval and completeness logic to the rankings and answers
captured with real API calls (30 golden questions, 38 products).

| Measure | Before | After |
|---|---|---|
| Mean product recall@5 | 0.844 | 0.889 |
| Questions with better / worse recall | | 2 / 0 |
| Recorded answers the completeness check would extend | | 1 of 31: the known incomplete answer |

The two improved questions are "Which paddles have a fiberglass face?" and "What is the cheapest
product you sell?". Both are now answered from the catalog. The first also lists two paddles with
fiberglass layers that the golden reference omits. This is a rescoring, not a new run: it says
nothing about generated answer quality. [Raw](../reports/phase3/recorded.json).

## Live evaluation (not run)

### Budget

From the project's logged per-call averages (`make eval-budget`):

| Item | Estimate (USD) |
|---|---|
| 144-question run, baseline (158 requests) | 0.08 if all `gpt-4o-mini`, 0.85 if all `gpt-4o` |
| 144-question run, improved (101 model requests) | 0.05 to 0.55 |
| RAGAS faithfulness and relevancy, both versions | about 1.04, **assumed** at 0.006 per answer; judge tokens were never logged |
| Embeddings | well under 0.01 |
| **Total** | **about 1.2 to 2.5** |

### Procedure

Both versions must use the same models, `top_k` (default 5), judge settings and the committed 35
products, each starting from an empty cache. Each checkout has its own index, so cache state is not
shared.

```bash
git worktree add ../baseline fcf2b74
```

In `../baseline`, copy your `.env`, then run `make setup load-data serve`. In this checkout:

```bash
uv run python scripts/eval_harness.py live --label baseline --approve-spend --max-usd 1
```

Stop that server, then in this checkout run `make load-data clear-cache serve` and:

```bash
uv run python scripts/eval_harness.py live --label improved --approve-spend --max-usd 1
```

```bash
uv run python scripts/eval_harness.py compare reports/phase3/live_baseline.json reports/phase3/live_improved.json
```

```bash
uv run python scripts/eval_harness.py ragas reports/phase3/live_improved.json --approve-spend
```

Run `ragas` on the baseline file too. `--max-usd` stops on an estimate that excludes embeddings.

### What a live run will and will not establish

- Completeness, recall, refusals, guard outcomes, latency and cost per category.
- RAGAS context recall and precision are **not** computed for this set, which has required facts but
  no reference answers. `make eval` still produces all four on the 30 golden questions, outside the
  request path.
- One run per version cannot support a significance claim. Repeat runs and a paired bootstrap are
  needed for that.
- "Refused correctly" is a phrase match and needs a manual read.

## Effect on the course demonstrations

The planner was run over the questions quoted in `INSTRUCTIONS.md`, the runbook and the scripts.
The routing, cache, guardrail and streaming demonstrations still reach a model. Seven of the golden
questions are now answered from the catalog when sent to `/query`. `make eval` calls the pipeline
directly, so it still generates an answer for all 30. `STRUCTURED_ANSWERS=false` turns catalog
answers off.
