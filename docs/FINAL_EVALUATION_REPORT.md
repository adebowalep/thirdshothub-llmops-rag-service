# Final evaluation report

What is known about the service after the catalog fact-checker, and what is not. One paid run was
made for it: 107 judge calls on 2026-12-08, $0.037.

## Four kinds of evidence

| Kind | What it can show | Used for |
|---|---|---|
| Automated tests (fake models) | The code does what it is written to do | Wiring, rules, regressions |
| Offline replay of recorded outputs | How new code treats old real answers | Fact-checker comparison |
| Real judge on prepared answers (paid) | How checker and judge combine on those answers | Reserved benchmark |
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
| Reserved: false answers accepted, judge alone → combined | 0.167 → 0.019 | 95% interval of the change -0.241 to -0.056; same author, one judge call each |
| Reserved: correct answers rejected, judge alone → combined | 0.283 → 0.075 | Interval -0.321 to -0.113; same caveats |
| Reserved: answers decided without the judge | 74 of 107 | Real answers are mostly **not** decided: see next row |
| 314 recorded live answers: verified / left to judge / withheld | 6 / 289 / 19 | Real model output |
| Of the 19 withheld, containing a real error | 19 | [Hand check](../reports/fact_checker/ADJUDICATION.md), not independent |

All four conditions of the pass rule, fixed before the reserved run, were met. The judge was given
every record in the answer's categories rather than live retrieval results, so its rates here are
not comparable with the 44-answer test or with the service. The combined system's
[five mistakes](../reports/fact_checker/COMPARISON.md#answers-the-combined-system-got-wrong) were all
on answers the checker left to the judge.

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

## Not yet run

The checker inside a live service. In the course workspace, follow the
[demo runbook](../demo/DEMO_RUNBOOK.md); one generated answer costs about a cent and needs approval.
The judge verdicts above are in `reports/fact_checker/reserved_judge_calls.jsonl`.

## Reproduce the free parts

```bash
python scripts/evaluate_factcheck.py run
```

```bash
python scripts/audit_labels.py
```

```bash
python scripts/evaluate_factcheck.py report
```

`run` overwrites the result files and timings. If the checker is changed after reading reserved
results, that set is no longer a fresh test and a new one is needed.
