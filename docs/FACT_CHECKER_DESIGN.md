# Catalog fact-checker: design

Code: [`src/verification/`](../src/verification). Results:
[comparison](../reports/fact_checker/COMPARISON.md). This document describes what was built; it was
written after the code.

## Why

An LLM judge compares an answer with retrieved text. In recorded tests it
[accepted about 1 in 3 unsupported answers](JUDGE_REGRESSION_INVESTIGATION.md#result), including "no
paddle is over 8.35 oz" next to an 8.4 oz paddle, and it rejected some correct rankings. Prices,
weights, rankings and "none of our paddles" can be settled by reading the records.

## Where it sits

Before this change:

```text
generate -> answer checks -> LLM judge -> off-topic -> completeness -> redaction -> cache
```

After:

```text
generate -> answer checks -> fact-checker -+-> contradicted or unbacked promise: withhold
                                           +-> verified: skip the judge
                                           +-> anything else: LLM judge
                                           (then off-topic, completeness, redaction, cache)
```

Questions the catalog path already answers never reach it: their answers are built from the records.

## Reused parts

| Part | From |
|---|---|
| Records and their version | `src/catalog/store.py`, so ingestion updates apply at once |
| Attribute values and weight ranges | `src/catalog/attributes.py` |
| Withheld message, redaction, spans, counters | existing modules |

The query planner is not used to read answers, which are worded differently from questions. It does
read the question when choosing which catalog facts to show with a withheld answer.

## Claims it can check

| Kind | Examples | Contradiction codes |
|---|---|---|
| Value of a named product | price, weight (oz, lb, g), length, width, handle, grip, capacity, holes, compartments | `wrong_value` |
| Shape and category | "is a widebody paddle" | `wrong_shape`, `wrong_category` |
| Two named products | "lighter than", "$20 cheaper" | `wrong_comparison`, `wrong_difference` |
| Superlative | "the cheapest Selkirk paddle", "nothing is lighter than" | `wrong_ranking`, `outside_scope` |
| Threshold and range | "under $150", "between 7 and 8 oz" | `threshold` |
| Lists, counts and denials | "we have none over...", "three paddles", "only" | `false_denial`, `listed_does_not_qualify`, `omitted_match`, `wrong_count` |
| Commercial promise | warranty, refund, free shipping not in any record | `unsupported_commitment` |

Product names must identify one product: an alias shared by two products identifies neither.

**Not checked:** feel, suitability, advice, stock, availability, materials and other free text,
products that are not in the catalog, restrictions such as "waterproof" or "for beginners",
negative filters, pronouns across paragraphs, and languages other than English.

## Results and statuses

Each claim records an id, kind, status, product ids, attribute, the normalised claimed value,
catalog evidence, a reason code and, for set and superlative claims, their scope (category, shape,
brand and numeric limit). It never stores the answer's wording.

| Status | Meaning |
|---|---|
| `SUPPORTED` | The records show it |
| `CONTRADICTED` | The records disprove it |
| `INSUFFICIENT_EVIDENCE` | Not listed, inside a listed range, approximate, or an unmodelled restriction |
| `NOT_APPLICABLE` | Reserved; text with no checkable claim currently produces no claim at all |

## Decisions

| Decision | Reason |
|---|---|
| A contradiction withholds the answer; the judge is not asked | A model must not overrule the records |
| Missing information is never a contradiction | Absence from a record proves nothing |
| The judge is skipped only if **every word** is accounted for | Otherwise an unchecked sentence would ride on a checked one |
| Words the parser does not know lead to the judge, not to rejection | A correct answer should not be lost to a parsing gap |
| A list is required to be complete only if it is presented as complete | "Some options include..." is not a claim of completeness |
| A backpack filed under accessories may or may not be listed as a bag | The catalog and a shopper disagree |
| A withheld answer shows catalog facts, not a rewrite | No second model call, and nothing new to invent |
| A fact is shown only if it answers the question ([`corrections.py`](../src/verification/corrections.py)) | A disproved sentence can be about another limit or product than the one asked for |
| If no fact answers the question, the answer is only withheld | A safe non-answer is better than an unrelated one |
| `FACT_CHECK=true` by default | It adds no cost; set false to return to the judge alone |

## Failure handling

If the checker raises, the error type is logged, `fact_check_errors` is counted and the judge
handles the answer, so behaviour falls back to what it was before. The existing fail-open and
`JUDGE_FAIL_CLOSED` settings then apply.

## Caching and streaming

- Withheld answers are never cached. A verified answer is cached like a judge-approved one.
- Cached entries already carry the catalog version and are rejected after any catalog change, so a
  price edit cannot leave a stale verified answer.
- **Strict streaming** (`STREAM_BUFFER_UNTIL_CHECKED=true`) releases nothing until the checks pass.
- **Interactive streaming cannot retract text.** The caller has already received it; the final
  event carries `blocked_by` with the reason codes so a client can mark or remove it.

## Performance and security

- No network or model calls. Median under 1 ms on recorded answers
  ([measured](../reports/fact_checker/COMPARISON.md#5-speed-and-cost)); about 0.3 s on an
  artificial 18,000-character answer (one laptop). Set `MAX_COMPLETION_TOKENS` to bound this.
- `blocked_by` holds reason codes only, never answer text.
- Corrections are built from catalog records and pass the same redaction as other output. They do
  put catalog field values into a response, as exact catalog answers already do; ingestion's
  quarantine of instruction-like products is the control there.
- It is not a prompt-injection defence.

## Testing

[Unit tests](../tests/verification/test_verifier.py) cover the recorded judge failures, units,
boundaries, ranges, ambiguous and unknown products, catalog changes and odd input.
[Request tests](../tests/verification/test_request_paths.py) cover both endpoints, caching, strict
and interactive streaming, the off switch and a failing checker.
[Correction tests](../tests/verification/test_corrections.py) cover which facts are shown, and
[integration scenarios](../tests/integration/test_fact_checker_live.py) run through both endpoints.
None makes a paid call. The running service was checked once, with injected answers and with the
real model: [integration report](../reports/integration/FACT_CHECKER_LIVE_VALIDATION.md).

## Known weaknesses

See [the hand check](../reports/fact_checker/ADJUDICATION.md#weaknesses-seen-not-fixed-to-keep-the-reserved-set-unused-for-tuning).
The checker is a set of English patterns over a 35-product catalog. New phrasing will mostly go to
the judge, and a pattern can misread a sentence it has not met.
