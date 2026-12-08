# v2: an additional internal benchmark

94 questions (59 `reserved`, 35 `dev`) in eleven categories. [`questions.jsonl`](questions.jsonl) is
frozen by the hashes in [`MANIFEST.json`](MANIFEST.json); the git history records when.

- **Labels** are computed from the product files by
  [`scripts/build_eval_v2.py`](../../../scripts/build_eval_v2.py), which imports nothing from the
  application.
- **Not independent.** The same author wrote the application and these questions, and knows how the
  query planner works. Questions from someone else would be a stronger test.
- **Not yet reviewed.** [`review_sheet.csv`](review_sheet.csv) has empty `reviewer_decision` and
  `notes` columns for a person to fill in. No label has been approved.
- **Run once**, on 2026-12-08, in the [controlled comparison](../../../docs/EVALUATION.md#controlled-comparison).
  The `reserved` questions have now been seen, so they are a regression set from here on. Do not edit
  questions or labels; corrections go in a `v3`.

**Catalog updates** are not questions here, because the harness only sends queries. They are covered
by [`tests/catalog/test_sync.py`](../../../tests/catalog/test_sync.py) and demonstrated by scenario 3
of the [demo](../../../demo/DEMO_RUNBOOK.md).
