# Baseline before phase 3

The reference point is `main` at commit `fcf2b74`, before structured queries, completeness checks,
catalog synchronisation and service controls.

## Previously measured, with real API calls

Captured on 2026-12-07 in the course workspace, **before** the redaction and reliability changes that
were already on `fcf2b74`. They describe an earlier implementation, not this one.

| Measure | Value | Source |
|---|---|---|
| Faithfulness / answer relevancy | 0.870 / 0.849 | [eval_results.json](../reports/eval_results.json) |
| Context recall / precision | 0.867 / 0.718 | same |
| Context precision, cross-catalog | 0.372 | [RESULTS.md](RESULTS.md) |
| Product recall@5, all / cross-catalog | 0.844 / 0.718 | [topk_results.json](../reports/topk_results.json) |
| Estimated routing saving | 58% | [cost_log_full.jsonl](../evidence/cost_log_full.jsonl) |

## Weaknesses found in the code and evidence

| Area | Baseline behaviour |
|---|---|
| Lists, filters, superlatives | Top-k search; saw 5 of 13 paddles |
| Incomplete answers | One captured: asked for face, core and price, answered face only |
| Deleted products | Stayed in the index |
| Re-delivered products | Re-embedded every time |
| Files dropped while stopped | Never processed |
| Cache | Could serve an answer for a different filter or direction ("cheapest" for "most expensive") |
| Judge failure | Answer served **and cached** |
| Access | No authentication, rate limit or spend ceiling |
| Evaluation | 30 questions, `gpt-4o` only, bypassing routing and guards |

## Not verified at the time of writing

When this was written, nothing on `fcf2b74` or later had been re-measured with a live model (a live
run was made afterwards: [EVALUATION.md](EVALUATION.md#live-evaluation)). Latency, answer quality, the
DeBERTa and NER models, and cost are unverified for both the baseline and the new code until the
paid runs in [EVALUATION.md](EVALUATION.md) are executed.
