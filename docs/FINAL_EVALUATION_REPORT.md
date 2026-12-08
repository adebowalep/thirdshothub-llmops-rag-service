# Final evaluation report

What is known about the service after the catalog fact-checker, and what is not. No new paid calls
were made for this report.

## Four kinds of evidence

| Kind | What it can show | Used for |
|---|---|---|
| Automated tests (fake models) | The code does what it is written to do | Wiring, rules, regressions |
| Offline replay of recorded outputs | How new code treats old real answers | Fact-checker comparison |
| Live model runs (earlier, paid) | Behaviour with real models on a small set | Completeness, recall, RAGAS, latency |
| Estimates | Arithmetic from token logs and list prices | Cost and routing saving |

**No live run has included the fact-checker.**

## Datasets

| Set | Size | State |
|---|---|---|
| `data/eval/v1` | 144 questions | Frozen |
| `data/eval/v2` | 94 (59 reserved) | Frozen; one label found wrong, three ambiguous |
| `data/eval/v3` | 94 | v2 with the one correction; no run has used it |
| `data/eval/judge` | 44 fixed answers | Frozen labels; used to design the checker |
| `data/eval/factcheck/v1` | 33 development, 107 reserved | Frozen before the checker code; reserved run once |

All labels were written by the author of the code. **None has been independently reviewed.** The
[audit](../data/eval/v2_review/AUDIT.md) and [checklist](../data/eval/v2_review/NEEDS_JUDGEMENT.md)
are ready for a reviewer.

## Configuration

Judge: `gpt-4o-mini`, prompt `prompts/judge.j2`, temperature 0. Answer models: `gpt-4o-mini` and
`gpt-4o`. Checker commit, file hashes and pass rule: `reports/fact_checker/run.json`.

## Results

Full tables and intervals: [fact-checker comparison](../reports/fact_checker/COMPARISON.md).

| Measure | Result | Strength |
|---|---|---|
| 44 recorded answers: false acceptance, judge alone → combined | 0.37 → 0.00 | **Development data.** Expected to look better than on new answers |
| Same: false rejection | 0.155 → 0.00 | Same |
| Reserved: false answers blocked by the checker alone | 47 of 54 | Same author, templated answers |
| Reserved: false answers wrongly verified | 0 of 54 | Same |
| Reserved: correct answers wrongly blocked | 0 of 53 | Same |
| Reserved: answers decided without the judge | 74 of 107 | Real answers are mostly **not** decided: see next row |
| 314 recorded live answers: verified / left to judge / withheld | 6 / 289 / 19 | Real model output |
| Of the 19 withheld, containing a real error | 19 | [Hand check](../reports/fact_checker/ADJUDICATION.md), not independent |

The pass rule's two checker-only conditions were met. Its two conditions needing judge verdicts on
the reserved set are **untested**.

On real answers the checker decides few: 25 of 314. Its value is catching a specific kind of
confident error, not replacing the judge or cutting much cost.

## Earlier live results (unchanged, not re-run)

[Before and after](EVALUATION.md#live-evaluation), [controlled comparison](EVALUATION.md#controlled-comparison),
[injection](../reports/security/INJECTION_EVALUATION.md) and
[trace privacy](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md). Historical files were not edited.

## Remaining failures and risks

- Descriptive, advisory and unlisted claims depend on a judge that accepts many unsupported ones.
- Errors the checker missed in the 289 deferred live answers have not been counted.
- One missed false denial and two spurious reason codes were seen
  ([details](../reports/fact_checker/ADJUDICATION.md#weaknesses-seen-not-fixed-to-keep-the-reserved-set-unused-for-tuning)).
- A correction states what the records say about the wrong claim; it may not answer the question.
- Interactive streaming delivers text before any verdict.
- The automatic completeness score looks only for expected values in the text.
- Injection filters miss some attacks. The service is **not production-ready** and is not deployed.

## To finish the comparison (paid, needs approval)

107 calls to `gpt-4o-mini`, estimated $0.04, capped at $0.25. In the course workspace, with the
branch checked out and `OPENAI_API_KEY` and `OPENAI_BASE_URL` in the environment:

```bash
python scripts/evaluate_factcheck.py judge --approve-spend
```

```bash
python scripts/evaluate_factcheck.py report
```

To see the checker in a live service, run the [demo runbook](../demo/DEMO_RUNBOOK.md) there; one
generated answer costs about a cent.

## Reproduce the free parts

```bash
python scripts/evaluate_factcheck.py run
```

```bash
python scripts/audit_labels.py
```

`run` overwrites the result files and timings. If the checker is changed after reading reserved
results, that set is no longer a fresh test and a new one is needed.
