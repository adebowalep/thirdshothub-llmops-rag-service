# Top-k sweep: TEMPLATE (no values measured yet)

`make eval-topk-sweep` writes the measured version to `reports/topk_results.md`.

| top_k | faithfulness | answer_relevancy | context_recall | context_precision |
|---|---|---|---|---|
| 3 | UNMEASURED | UNMEASURED | UNMEASURED | UNMEASURED |
| 5 | UNMEASURED | UNMEASURED | UNMEASURED | UNMEASURED |
| 10 | UNMEASURED | UNMEASURED | UNMEASURED | UNMEASURED |

**Recommended top_k:** UNDECIDED

## Decision rule (fixed in advance, implemented in `src/evaluation/report.py`)

1. Composite = unweighted mean of the four metric means.
2. A setting is eligible only if no metric is missing on more than 10% of rows.
3. Choose the smallest eligible top_k whose composite is within 0.02 of the best.
