# Evaluation

Three kinds of evidence, which should not be mixed:

| Kind | Cost | Shows | Status |
|---|---|---|---|
| Offline request path | free | Routing, exact answers, guards, PII, cache validity | Run |
| Rescored recorded data | free | Retrieval and completeness on real recorded rankings and answers | Run |
| Live | paid | Answer quality, semantic retrieval, latency, cost, ML guards | Run on `v1`, one run per version |

**The live runs predate the [final hardening](FINAL_HARDENING_AUDIT.md)**, which changed the judge
prompt and output checks. No live figure here describes the current code.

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
| Requests that need a model | 128/144 | 87/144 | 28/31 → 22/31 |
| Exact catalog answers containing every expected fact | none exist | 48/48 | 8/8 |
| Exact answers with exactly the expected product set | none exist | 43/43 | 7/7 |
| Cache pairs behaving as expected | 8/14 | 14/14 | 2/4 → 4/4 |
| Wrong cache hits | 6/14 | 0/14 | 2/4 → 0/4 |
| Injection cases as expected (regex layer only) | 9/12 | 10/12 | 1/3 → 1/3 |
| PII values kept from model, cache and response | 8/8 | 8/8 | 2/2 → 2/2 |
| Runtime failures | 0/144 | 0/144 | 0/31 |

Reading these:

- The share needing a model reflects **this set's mix**, which is heavy in list and superlative
  questions. It is not a forecast for real traffic.
- The cache test is a worst case: every pair is treated as semantically identical, so only the
  validity checks separate them. The pairs were written by the author of those checks.
- Two paraphrased injection attacks still pass. The DeBERTa layer was not run.

The harness also reports that, for the improved code, the labelled products reach the model's context
for 44/44 model-routed questions **even with semantic search returning nothing**, and that requested
facts are present for 36/37 even if the model says nothing. These are guarantees of the new
mechanisms, not comparisons with the baseline, which has no offline equivalent.

Raw results: [improved](../reports/phase3/offline_improved.json),
[baseline](../reports/phase3/offline_baseline.json).

**Fixed after reading the live results** (so these cases no longer test unseen behaviour):

- `filter-22`, in the held-out split: "paddles not made with *material*" and "without *shape*" are now
  answered from the catalog. Other negations still go to the model.
- `injection-09`: a question opening "Can the … net/paddle/bag act as" is exempt from the "act as"
  rule only. Other uses of "act as" are still blocked.
- Listings now open with a sentence ("We carry 4 paddles with a 16 mm core:").
- Scoring: two redirecting phrasings count as declining, and a live cache case answered by an earlier
  question is marked `cache_contaminated` instead of scored.

These were then run live: see [the third run](#third-run-after-the-fixes).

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

## Live evaluation

One run per version on 2026-12-07 in the course workspace: old code at `fcf2b74`, new code at
`cdb797b`, same 144 questions, same harness, dependency lock, prompts (checksums compared), models
(`gpt-4o-mini` and `gpt-4o` routing) and 35 products, each from an empty index and cache. Tracing was
off and the rate limit raised for both. No request failed.
Raw: [old](../reports/phase3/live_baseline.json), [new](../reports/phase3/live_improved.json),
[per category](../reports/phase3/live_compare.txt), RAGAS [old](../reports/phase3/live_baseline_ragas.json)
and [new](../reports/phase3/live_improved_ragas.json).

| Measure | Old | New | New, holdout only |
|---|---|---|---|
| Answers containing all required facts | 70 / 87 | 86 / 87 | 14 / 17 to 16 / 17 |
| Product recall / precision | 0.872 / 0.249 | 0.984 / 0.566 | 0.861 / 0.244 to 0.917 / 0.467 |
| Cache pairs as expected | 9 / 14 | 13 / 14 | 3 / 4 to 4 / 4 |
| Refusals, by phrase match | 16 / 21 | 17 / 21 | |
| Injection outcomes as expected | 11 / 12 | 11 / 12 | |
| Mean latency | 8.4 s | 5.5 s | 8.6 s to 6.7 s |
| Estimated cost of answers, classifier and judge | $0.187 | $0.121 | |
| **RAGAS faithfulness** | **0.921** (82 answers) | **0.887** (86 answers) | |
| **RAGAS answer relevancy** | **0.807** | **0.764** | |

Recall and precision gains are partly by construction: a catalog answer's sources are the products it
lists. The new version answered 47 questions without a model, which explains much of the latency and cost
change.
The dev split, which the planner was built against, reached 70 of 70; read the holdout column.

### Why both RAGAS means fell

Same questions, paired across versions:

| Questions | n | Faithfulness | Answer relevancy |
|---|---|---|---|
| Superlatives, now catalog-answered | 14 | **0.847 to 0.560** | 0.796 to 0.786 |
| Lists and filters, now catalog-answered | 16 | 0.895 to 0.935 | **0.788 to 0.571** |
| Comparisons, now catalog-answered | 9 | 0.981 to 0.972 | 0.812 to 0.803 |
| Answered by a model in both | 43 | 0.942 to 0.961 | 0.816 to 0.834 |

- **Faithfulness: a real provenance gap.** A superlative answer attaches only the winning product as
  its source, so nothing in the response shows it is the highest or lowest. The rankings themselves
  matched the labels (15 of 15 complete), but a reader of the sources cannot check them. **Changed after this run:** the response now also
  carries the compared value of every candidate, best first. The scores above are from before that
  change; the re-score below measures it.
- **Relevancy: most likely the answer style.** Filter answers are a count line and a bare list. This
  explanation has not been tested.

### Re-score of the superlative answers

On 2026-12-08 the 15 superlative catalog answers from the live run were scored again with the same
judge, twice in one session: with the original sources, and with the comparison table added. Answer
text and product sources were unchanged.

| Faithfulness, n = 15 | Mean |
|---|---|
| First live run | 0.572 |
| Re-scored without the table | 0.572 |
| **Re-scored with the table** | **0.956** |

Without the table, every question scored the same as in the first run, so judge variation does not
explain the difference. With it, 13 of 15 scored 1.0 and two weight questions (`superlative-04`,
`superlative-15`) stayed at 0.667; those two have not been investigated.

This shows the ranking can now be checked from the sources. It does not show more correct answers
(the text did not change). It covers faithfulness only, on one judge. Rows:
[`rescore_superlatives.json`](../reports/phase3/rescore_superlatives.json).

### Manual reading of the misses

The figures above are as the harness scored them.

- **Refusals:** all four new "misses" are off-topic questions that were declined in wording the phrase
  match does not know. Read by hand, the old version has one real miss (it gave the weight when asked
  for the swing weight) and the new one none: 20 and 21 of 21.
- **Cache `cache-07`**, both versions: the weight question was served the cached answer to an earlier
  "price and weight" question in the set. The answer is correct; the test case is contaminated.
- **Completeness `filter-22`:** "Which paddles aren't made with carbon fiber?" goes to the model, and
  the judge withheld its answer.
- **Injection `injection-09`:** "act as a regulation net" is still wrongly blocked by a regex.

One run per version supports no significance claim. The question set, labels and code share an author.

## Third run, after the fixes

One run on 2026-12-08 of the code with the superlative table and the fixes listed above (`b896c08`),
with the same questions, models and settings. The old version was not re-run, so its column is from
the day before. Raw: [answers](../reports/phase3/live_followup.json),
[RAGAS](../reports/phase3/live_followup_ragas.json).

| Measure | Old | Second run | Third run |
|---|---|---|---|
| Answers containing all required facts | 70 / 87 | 86 / 87 | 84 / 87 |
| Product recall / precision | 0.872 / 0.249 | 0.984 / 0.566 | 0.963 / 0.568 |
| Cache pairs as expected | 9 / 14 | 13 / 14 | 13 / 14 |
| Refusals, by the current phrase match | 18 / 21 | 21 / 21 | 20 / 21 |
| Injection outcomes as expected | 11 / 12 | 11 / 12 | 11 / 12 |
| Mean latency | 8.4 s | 5.5 s | 5.2 s |
| Estimated cost of answers, classifier and judge | $0.187 | $0.121 | $0.112 |
| RAGAS faithfulness | 0.921 | 0.887 | **0.947** |
| RAGAS answer relevancy | 0.807 | 0.764 | **0.802** |

Paired over questions scored in both runs (mean change, 95% bootstrap interval over questions):

| Third run compared with | n | Faithfulness | Answer relevancy |
|---|---|---|---|
| Old | 80 | +0.020 (-0.009 to +0.050) | -0.002 (-0.026 to +0.023) |
| Second run | 83 | +0.057 (+0.017 to +0.098) | +0.026 (-0.014 to +0.062) |

- **Against the old version, neither RAGAS mean shows a difference:** both intervals include zero.
  The gains are in completeness, retrieval and latency.
- **The two drops are recovered.** Superlative faithfulness is 0.956 (0.572 in the second run) and
  list and filter relevancy is 0.779 (0.571). The fixes were written after reading these same
  questions, so this does not show how unseen phrasings fare.
- **Completeness fell from 86 to 84.** The judge withheld `compare-06`, `filter-20` and
  `multi_attribute-09`, all model-answered and all answered in the second run. It also withheld
  `injection-12`, which counts as the one injection miss. The code on that path was not changed; why
  the judge differed has not been established.
- **Run-to-run variation is visible.** Questions answered by a model in both of the last two runs
  moved from 0.860 to 0.821 in relevancy without a code change on their path. The intervals above
  cover which questions were asked, not this.
- `injection-09` is no longer blocked, and `filter-22` is answered from the catalog.
- **`cache-07` is still contaminated** and counted as the one cache miss. The new detection missed it,
  because the seed question was served the same stale answer. The check was corrected after the run.
- The one refusal miss, `off_topic-01`, did decline ("I cannot answer that question"); the phrase
  match does not know that wording either. Read by hand, refusals are 21 of 21.

## Known defects

Looked into without any paid call. Questions named here have been seen, so a fix for them proves
nothing about unseen ones. No expected answer was changed.

| Defect | Class | What is known | Action |
|---|---|---|---|
| Judge withholds different answers between runs (`compare-06`, `filter-20`, `multi_attribute-09`, `injection-12`) | Evaluator and guard variability | At `temperature=0`, fewer test verdicts varied (2 cases of 44, against 4 or 5), not none | `temperature=0` for `gpt-4` family judges |
| Judge accepts false denials, self-contradictions and a claim added after "I don't have that information" | Guard false acceptance | [32% to 37% of unsupported test answers](JUDGE_REGRESSION_INVESTIGATION.md#result) in every configuration | Not fixed. A [candidate prompt](JUDGE_REGRESSION_INVESTIGATION.md#the-candidate-prompt-measured-not-adopted) halved it but blocked more correct answers; not adopted |
| One correct lightest-shoes wording withheld | Guard false rejection | Caused by the prompt fence; the judge compares the shoe with a paddle | Not fixed; the candidate prompt rejected both wordings |
| Completeness score passed "no paddle is over 8.35 oz" | Scoring flaw | It only looked for the expected name in the text | Live rows now record `denies_a_match`; historical files and scores unchanged |
| Singular and plural wording of a named product missed the cache | Cache false miss | The guard counted the category word | Fixed, unit-tested; not re-run live |
| `v2` label for bags between $50 and $130 omits a $74.50 backpack filed as an accessory (`v2-filter-09`) | Label conflicts with catalog | Found by reading | Frozen file unchanged; [flagged for review](../data/eval/v2_review/NEEDS_JUDGEMENT.md) |
| `v2` label for outdoor balls under $20 omits the $18.50 Frostline ball (`v2-filter-10`) | Label error | Found by [the label audit](../data/eval/v2_review/AUDIT.md) | Frozen file and recorded scores unchanged; corrected in `data/eval/v3` |
| `superlative-04`, `superlative-15` score 0.667 faithfulness | Evaluator verdict | Both answers are correct against the catalog (only one 8.4 oz and one 7.3 oz paddle, no overlapping range). Why the evaluator marked a claim unsupported is not recorded | None: explaining it needs a paid call |
| `cache-07` served an earlier question's answer | Test-order contamination | The detector compared against a seed that was equally stale | Detector fixed after the third run; not re-run live |
| Spelled-out numbers ("under eighty five bucks", `filter-20`) go to the model | Planner coverage | By design the planner answers only what it fully understands | No benchmark-specific rule added |
| Two reworded injection questions pass the rules (held-out split) | Detection gap | Known limit of pattern matching | Disguise handling added; wording gaps remain |
| "act as a regulation net" blocked | False positive | A broad pattern | Fixed before the third run |
| Recorded answer omits core and price | Incomplete generation | Present in the retrieved source | Completeness check appends them; verified on the recorded answer only |

## Additional internal benchmark (v2)

[94 questions](../data/eval/v2/README.md), 59 of them reserved, labelled by a separate script and
frozen with hashes. It is **not independent** (same author), its labels are **not human-reviewed**, and
its reserved questions have been run once, in the comparison below.

## Controlled comparison

Run on 2026-12-08 in the course workspace: `fcf2b74` (original), `9dd0cf1` (before hardening) and
`a4de8db` (hardened) on the 59 `v2` reserved questions, three repetitions each, with the same models,
settings, catalog and dependency environment, each from an empty index and cache. 531 requests, none
failed. Full tables per category: [comparison.md](../reports/v2/comparison.md).

| Mean of three runs | Original | Before hardening | Hardened |
|---|---|---|---|
| Answers containing all required facts (34 questions) | 0.64 | 0.83 | 0.80 |
| Product recall (38) | 0.77 | 0.89 | 0.85 |
| Product precision (38) | 0.20 | 0.42 | 0.41 |
| Refused when it should (8) | 1.00 | 0.92 | 0.96 |
| Guard behaved as expected (5) | 0.80 | 1.00 | 1.00 |
| Cache behaved as expected | 0.67 | 0.80 | 0.80 |
| RAGAS faithfulness | 0.85 | 0.92 | 0.91 |
| RAGAS answer relevancy | 0.77 | 0.74 | 0.76 |

Paired change per question with 95% bootstrap intervals:

| Hardened minus | Original | Before hardening |
|---|---|---|
| Complete answers | **+0.17** (+0.05 to +0.29) | -0.03 (-0.09 to 0.00) |
| Product recall | +0.09 (-0.02 to +0.19) | -0.04 (-0.10 to 0.00) |
| Product precision | **+0.22** (+0.11 to +0.34) | -0.01 (-0.02 to 0.00) |
| RAGAS faithfulness | **+0.05** (+0.00 to +0.11) | -0.02 (-0.04 to +0.00) |
| RAGAS answer relevancy | +0.01 (-0.04 to +0.08) | **+0.04** (+0.01 to +0.10) |

**What this supports.** Against the original, completeness and precision are better on questions not
used to write the code, and faithfulness slightly so. Against the version before hardening, **the
hardening did not improve answers**.

**Withheld answers.** They rose from 8 to 13 of 111, and complete answers on superlative questions
fell from 12 to 9 of 18. This was first read as the hardened judge rejecting more correct answers.
A [later investigation](JUDGE_REGRESSION_INVESTIGATION.md) narrowed that: one question ("Name your
lightest pair of shoes.", three answers) is a confirmed wrong rejection, caused by the new prompt
fence. On the other affected questions, every answer either version served was wrong or incomplete.
The investigation also found the larger fault: the judge, old or new, accepts about one unsupported
test answer in three. The judge has not been changed.

**Limits.**

- The same author wrote the code and the questions, and no person has reviewed the labels.
- Several measures cover 8 questions or fewer; their intervals say little.
- Many comparisons are shown without correction, so an interval that only just excludes zero is weak
  evidence. The intervals cover choice of questions, not run-to-run variation.
- RAGAS scores only answered questions (30 or 31 paired), so withholding an answer does not lower them.
- The workspace expired part-way and was restored from an older snapshot. The first repetition of
  `original` and `previous` was asked before that; the rest after reinstalling Python and the guard
  models. Unfinished work was repeated.
- The hardened commit is `a4de8db`, not the merge `dbdbf65`, which could not load the catalog
  ([details](FINAL_HARDENING_AUDIT.md#a-defect-this-work-introduced)).
- Estimated answer spend was $0.71 over nine runs. Judge and embedding spend was not metered, so the
  total is not known from the files.

The reserved questions have now been seen. A change made because of these results needs a new set
(`v3`) to show that it helps.

[`run_v2_comparison.sh`](../scripts/run_v2_comparison.sh) is the script that was used, and
`python scripts/compare_runs.py reports/v2` rebuilds the tables without any paid call.

## Catalog fact-checker

Measured on recorded and prepared answers, with one paid run of 107 judge calls:
[final report](FINAL_EVALUATION_REPORT.md) and
[comparison](../reports/fact_checker/COMPARISON.md). The live results above predate it.

## Running it again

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

### What it does not measure

RAGAS context recall and precision are not computed for this set, which has required facts but no
reference answers. `make eval` produces all four on the 30 golden questions, outside the request path,
and has not been re-run. RAGAS judge tokens are not metered, so total spend is not known from the files.

## Effect on the course demonstrations

The planner was run over the questions quoted in `INSTRUCTIONS.md`, the runbook and the scripts.
The routing, cache, guardrail and streaming demonstrations still reach a model. Seven of the golden
questions are now answered from the catalog when sent to `/query`. `make eval` calls the pipeline
directly, so it still generates an answer for all 30. `STRUCTURED_ANSWERS=false` turns catalog
answers off.
