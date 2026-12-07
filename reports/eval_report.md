Rows evaluated: 30

| metric | mean | median | p10 | p25 | min | max | n | missing | floor |
|---|---|---|---|---|---|---|---|---|---|
| faithfulness | 0.870 | 1.000 | 0.500 | 0.833 | 0.000 | 1.000 | 30 | 0 | 0.78 |
| answer_relevancy | 0.849 | 0.902 | 0.663 | 0.826 | 0.000 | 1.000 | 30 | 0 | 0.77 |
| context_recall | 0.867 | 1.000 | 0.600 | 1.000 | 0.000 | 1.000 | 30 | 0 | 0.75 |
| context_precision | 0.718 | 1.000 | 0.000 | 0.500 | 0.000 | 1.000 | 30 | 0 | 0.56 |

**Lowest-scoring metric:** `context_precision` (mean 0.718).

**Plausible cause:** context_precision averages 0.372 on 13 cross-catalog questions (superlatives, comparisons, 'which ...') versus 0.982 on 17 single-product questions. Likely mechanism (hypothesis, check the rows): Questions that need several products are the weak group. Each chunk holds one product, so the judge can reject right chunks one at a time.

Five lowest rows for `context_precision`:

| score | question |
|---|---|
| 0.000 | Which paddle is lighter the Selkirk AMPED S2 or the JOOLA Hyperion CFS 16? |
| 0.000 | What shoes do you carry? |
| 0.000 | Which paddles have a fiberglass face? |
| 0.000 | What paddle would you recommend for someone who plays singles? |
| 0.000 | Compare the Selkirk Team Backpack and Franklin Sling Bag. |

**Regression threshold:** `context_precision` mean >= 0.56. This run: mean 0.718, median 1.000, 10th percentile 0.000, range 0.000-1.000 over 30 questions. The floor sits 0.158 below the mean: the larger of 1.96 standard errors (0.152) and 0.05.

**Action on violation:** `make eval-gate` exits non-zero and the change does not ship. Re-run once to rule out judge nondeterminism. If it fails again, inspect the lowest rows and revert or bisect the most recent prompt, retrieval, corpus or model change.
