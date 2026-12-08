# Engineering review

A review of the submitted course project, what was changed, and what is still open. Later changes are
in the [final hardening audit](FINAL_HARDENING_AUDIT.md). Severity reflects
impact if the service handled real users, and on how credible the project looks to a reviewer.

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | High | The anonymiser's shared vault kept raw names and addresses for the life of the process | Fixed |
| 2 | High | Answers and returned source text were never checked for PII | Fixed for structural patterns; names and addresses open |
| 3 | High | Streaming sent unchecked text and had no error handling | Redaction, error event and optional buffering added; default verdict is still after the text |
| 4 | High | `async def` handlers made blocking calls, so one slow request stalled all others, including `/health` | Fixed; **not load-tested** |
| 5 | High | Documentation overstated injection defence, and catalog text could close the prompt's context block | Claims corrected and measured; marker escape fixed |
| 6 | High | Publication rights for the modified starter are unclear | Owner reports authorisation from Udacity: [LICENSING.md](LICENSING.md) |
| 7 | High | Cross-catalog questions retrieve poorly (precision 0.37, recall@5 0.72) | Structured queries and hybrid retrieval added later; live recall rose on a new 144-question set; RAGAS means fell, then recovered after fixes, with no distinguishable change from the original ([details](EVALUATION.md#third-run-after-the-fixes)) |
| 8 | Medium | The NER pass could rewrite regex placeholders (visible in a captured trace as `[REDACTED_[REDACTED_PERSON_1]BAN]`) | Fixed; tested with a fake model only |
| 9 | Medium | Judge failures were silent, a classifier error failed the request, and API calls could wait 10 minutes | Counters, fallback, 60 s timeout |
| 10 | Medium | Evaluation is small, single-run, `gpt-4o` only and bypasses routing and guards | A 144-question request-path harness added later, run live once per version |
| 11 | Medium | The fiberglass reference answer omits two paddles with fiberglass layers (`prod_026`, `prod_029`) | Recorded; golden set unchanged to keep results comparable |
| 12 | Medium | The quoted 77% saving re-priced classifier and judge calls at `gpt-4o` | README now leads with the 58% routing-only figure |
| 13 | Medium | A captured answer addresses one of three things asked | **Open** |
| 14 | Medium | No authentication, rate limit or spend ceiling | Static keys and per-process limits added later |
| 15 | Medium | No CI | Added |
| 16 | Low | Two of six benign test questions are blocked by regexes (for example "act as a damper") | **Open** |
| 17 | Low | One backpack is categorised as `accessories`, the others as `bags` | **Open** |
| 18 | Low | A runtime cost log was committed under a git-ignored path | Moved to `evidence/` |
| 19 | Low | Importing `src.optimization.routes` before the app raises a circular import (from the starter) | **Open** |

The first 20 commits on `main` group the finished course work by area. They were created together
and are not a record of how it was developed.

## An experiment that did not work

A category filter seemed an obvious fix for finding 7. Applied to the recorded rankings it changed no
recall figure at 3, 5 or 10, because the misses are within a category. It was removed. See
[RESULTS.md](RESULTS.md).

## Reading it as a hiring manager

| Question | Answer |
|---|---|
| Understandable in 30 seconds? | Yes: the title, first paragraph and results table say what it is and how it did |
| Architecture visible in two minutes? | Yes: one diagram |
| Achievements supported by evidence? | Yes for the numbers, which are regenerated from raw files in CI. They are small-sample, and the table says so |
| Working, reproducible demonstration? | **Partly.** Reproducible with your own key; tests run without one. Captured terminal output and Phoenix screenshots exist; there is no hosted demo or video |
| Limitations disclosed? | Yes |
| Engineering judgment? | Best shown by the rejected filter, the corrected cost figure and the retrieval analysis |
| Would it strengthen an application? | Yes, for LLMOps and applied AI roles, if the candidate can explain the retrieval weakness, the fail-open choice and what they would build next. It is course-derived, and should be presented that way |

## Still needed, and how to get it

These need a running service and paid API calls, so they were not run.

1. **Confirm nothing regressed** after the safety changes:

   ```bash
   make load-data
   ```

   ```bash
   make eval && make eval-report && make eval-gate
   ```

2. **Check the placeholder fix with the real NER model**: send `/query` a question containing a
   made-up IBAN and confirm the trace shows `[REDACTED_IBAN]` intact.
3. **Measure streaming through the route.** `make ttft` times generation only, so it does not include
   guards or the redactor's one-word delay.
4. **A short video** following the [demo script](../demo/DEMO_SCRIPT.md); Phoenix screenshots are in
   `docs/assets/demo/`.
5. **A load test** of a few concurrent requests, to confirm the thread-pool change.

## Next engineering steps

1. A structured query path for superlative, list and comparison questions, measured against the
   current recall figures.
2. A larger evaluation set that exercises routing and guards, repeated at least three times.
3. A controlled, repeated comparison on the [reserved questions](../data/eval/v2/README.md).

Steps 1 to 3 have since been done. What they showed is in [EVALUATION.md](EVALUATION.md), including the
largest open weakness: the [groundedness judge](JUDGE_REGRESSION_INVESTIGATION.md#result).
