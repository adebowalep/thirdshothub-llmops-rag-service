| top_k | faithfulness | answer_relevancy | context_recall | context_precision | composite | missing cells |
|---|---|---|---|---|---|---|
| 3 | 0.896 | 0.833 | 0.856 | 0.744 | 0.832 | 0 |
| 5 | 0.847 | 0.864 | 0.856 | 0.718 | 0.821 | 0 |
| 10 | 0.870 | 0.841 | 0.922 | 0.716 | 0.837 | 0 |

**Recommended top_k = 3** (rule: smallest eligible setting within 0.02 composite of the best).

Largest per-metric deltas behind that choice:
- Δ context_recall from top_k=10 to top_k=3: -0.067
- Δ faithfulness from top_k=5 to top_k=3: +0.049
- Δ answer_relevancy from top_k=5 to top_k=3: -0.031
- Δ context_precision from top_k=10 to top_k=3: +0.028

Tradeoff: the corpus has one chunk per product, so context size (and generation input cost) grows roughly linearly with top_k. Deltas smaller than about 0.02-0.05 on a 30-question set are within run-to-run noise.
