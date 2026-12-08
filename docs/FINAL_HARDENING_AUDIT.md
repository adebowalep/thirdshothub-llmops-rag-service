# Final hardening audit

Audit of `main` at `9dd0cf1`, and what the `final-hardening` branch changes. Everything here was
verified **offline** with fake models: no paid call, no model download, no running Phoenix. Live checks
made afterwards are in [the last section](#after-the-live-checks).

## Findings

### Critical security

| # | Found on `main` | Change | Verified by |
|---|---|---|---|
| S1 | The OpenAI auto-instrumentation exported full prompts and raw model output, before redaction | Allowlist filter on every exported span; instrumentation told to hide content | `test_telemetry_safety.py`, real OpenTelemetry SDK |
| S2 | The application's own spans carried the unredacted answer, source snippets and exception messages | Removed; exception type only | same, and `test_phoenix_backend.py` |
| S3 | Failure logs included exception text and, for an unreadable judge reply, its first 200 characters | Type, status and code location only | same |
| S4 | A withheld answer's judge reason, which can quote it, was returned in `blocked_by` | Fixed wording for blocked answers (`/query` and strict streaming) | `test_streaming_safety.py` |
| S5 | Strict streaming released the answer when the judge was unavailable | Withheld | same |

### Major reliability

| # | Found | Change |
|---|---|---|
| R1 | A disconnected or failed stream was never costed, so it bypassed the daily limit | Estimated spend logged as `stream_incomplete` |
| R2 | Product text could carry instructions into the model context | Quarantined at ingestion when it matches the injection rules |
| R3 | The judge prompt interpolated answer and sources with no boundary | Fenced as data; `temperature=0` for `gpt-4` family judges |
| R4 | Base64, invisible characters and full-width text passed the input rules | Normalised first: 14 to 17 of 32 attacks caught, 0 of 14 benign blocked |

### Evaluation weaknesses

| # | Weakness | State |
|---|---|---|
| E1 | One author wrote code, questions and labels | `v2` has labels from a separate script; **still not independent** |
| E2 | Labels never reviewed by a person | Review sheet prepared; **pending** |
| E3 | One live run per version; model and judge output varies | [Three-repetition comparison](EVALUATION.md#controlled-comparison) run on 2026-12-08 |
| E4 | Live figures describe code from before this branch | Stated in [EVALUATION.md](EVALUATION.md) |
| E5 | Latency, cost and quality of the hardened code are unmeasured | Measured: no gain over the previous version; more answers withheld, [one question wrongly](JUDGE_REGRESSION_INVESTIGATION.md) |

### Documentation inconsistencies

| # | Found | State |
|---|---|---|
| D1 | `EVALUATION.md` opened by saying live evaluation was not run, then reported three runs | Fixed |
| D2 | `SECURITY.md` described the trace leak as it stood | Updated |

### Optional improvements (not done)

- Declare the OpenTelemetry packages in `pyproject.toml`; they arrive through other dependencies.
- Redact judge reasons into fixed wording in interactive streaming too (the text is already sent).
- A root span for `/query/stream`.

## A defect this work introduced

The ingestion check (R2) added a circular import: on the merged commit `dbdbf65`, `make load-data`,
catalog sync and the file watcher failed at start-up, although the server and all tests passed. It was
found when the controlled comparison first ran, before any benchmark question was asked. Fixed by
importing the rules inside the check; `tests/integration/test_entry_points.py` now starts each script
in a fresh interpreter.

## Tests added or changed

New: `tests/security/test_telemetry_safety.py`, `test_defence_in_depth.py`,
`tests/evaluation/test_v2_set.py`, `tests/capstone/test_demo.py`. Extended:
`tests/security/test_streaming_safety.py`.

**Changed expectations:** `tests/tracing/test_phoenix_backend.py` asserted that content and exception
messages were recorded on spans. It now asserts they are not. `tests/conftest.py` fakes the new OTLP
module, and the dependency-order test knows `src/safe_log.py`.

## Behaviour changes to know about

- Traces no longer show question or answer text. Per-step latencies, models and costs remain.
  `TRACE_CONTENT=true` restores redacted text on the request span.
- A product whose text reads like instructions is refused at ingestion.
- The judge prompt changed, so judge decisions may differ from the recorded runs.

## Course and licensing

The course tracing evidence asks for per-step latencies, which are unchanged. The submitted archive
was made before this work and is not affected. The owner reports that Udacity has since authorised publication
([licensing](LICENSING.md)). No demo is hosted.

## Skeptical review

| Question | Honest answer |
|---|---|
| Architecture clear? | Yes: one request path, drawn in the README |
| Depth beyond calling an API? | Exact catalog queries, cache validity, catalog synchronisation, an export-side telemetry policy and spend controls. Much of the service skeleton is the course starter |
| Is the evaluation trustworthy? | As a regression check, yes. As evidence of quality, limited: repeated runs, but same author and unreviewed labels |
| Secure? | Better bounded, not secure enough for real data. Whole categories of injection pass the rules; with DeBERTa, 30 of 32 test attacks are caught |
| Reliable? | Failure paths are tested with fakes. No load test, single process |
| Reproducible? | Tests and offline reports yes; live figures need a key and will vary |
| Portfolio-ready? | As a walkthrough, yes, with real Phoenix screenshots. A video is still missing |
| What was borrowed? | [ATTRIBUTION.md](ATTRIBUTION.md), file by file |
| Weakest point | No independent evaluation, and a judge that accepts about 1 in 3 unsupported test answers |

## After the live checks

| Planned here | Outcome |
|---|---|
| Find why answers are withheld, and fix | [Investigated](JUDGE_REGRESSION_INVESTIGATION.md). Cause of the confirmed case found; judge **not** changed |
| Confirm Phoenix shows no content | [Verified with invented values](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md) and one trace on screen |
| Run the DeBERTa layer | [30 of 32 attacks with both layers](../reports/security/INJECTION_EVALUATION.md) |
| Review the `v2` labels | **Pending.** [Review pack](../data/eval/v2_review/NEEDS_JUDGEMENT.md) prepared; no approval recorded |

Found by these checks and fixed: API keys passed through redaction. Found and open: the judge's false
acceptance, and the classifier blocking messages that carried personal data and test tags.

## Next

1. Check numeric and ranking claims against the catalog in code; a [stricter prompt alone was not enough](JUDGE_REGRESSION_INVESTIGATION.md#the-candidate-prompt-measured-not-adopted). Confirm on new questions.
2. Have the `v2` labels reviewed.
3. Check the classifier's behaviour on ordinary questions that contain personal details.
