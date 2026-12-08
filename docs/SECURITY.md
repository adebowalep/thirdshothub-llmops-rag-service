# Security

This is a portfolio service. It has static API keys and basic limits, not user accounts or a hardened
deployment. Do not send it real personal data.

## Access and spend

- With `API_KEYS` empty, only direct requests from the same machine are served. Proxied requests are
  refused unless `ALLOW_UNAUTHENTICATED=true`. `make serve-proxy` sets it for the signed-in course
  workspace only. A reverse proxy that strips forwarding headers would look local: **set keys behind
  any proxy**.
- Keys are compared in constant time and never logged. Send them over TLS, which this service does not
  terminate.
- Rate limits and counters are per process and reset on restart.
- The daily ceiling covers logged completion costs, not embeddings (including those made by
  ingestion), and concurrent requests can overshoot it. Also set a budget at the provider.
- Validation errors never echo submitted values.

## What can go wrong, and what is in place

| Risk | Control | Remaining gap |
|---|---|---|
| Direct prompt injection | 16 regex patterns, then a DeBERTa classifier on a miss | No classifier is complete; see below |
| Indirect injection from catalog text | Ingestion quarantines products whose text matches the injection rules; context framed as data; marker strings stripped; the model is given no tools; the judge prompt fences answer and sources | Instructions worded to pass the rules reach the model, which can still follow them |
| PII in questions | Regex and NER redaction before LLM, cache and traces | NER misses things; regexes check format only |
| PII and keys in answers | Structural patterns and recognisable API key formats removed from answers, source text, streamed tokens and judge reasons | Names and postal addresses are not scanned, because NER would also redact product names such as "Ben Johns" |
| Unsupported answers | Prompt-leak and empty-answer check; [catalog fact-checker](FACT_CHECKER_DESIGN.md) for prices, weights, rankings and lists; LLM judge; lists and superlatives come from catalog records; unverified answers are not cached | `/query` fails open unless `JUDGE_FAIL_CLOSED=true`; the judge [accepted about 1 in 3 unsupported test answers](JUDGE_REGRESSION_INVESTIGATION.md#result) |
| Unsupported streamed answers | Verdict on the final event; strict mode holds all text until checks pass | Interactive mode (the default) has already delivered the text |
| Cost abuse | Keys, rate limit, size limits, daily ceiling | See above |
| Accidental deletion | Explicit delete events; guarded reconciliation | Anyone who can write to `data/inbox` can change the catalog |
| Secret leakage | `.env` is git-ignored; preflight and packaging scan for key patterns | No server-side secret scanning is configured by this repository |
| Information exposure | `/metrics` and `/cost-dashboard` need access; structured errors hide internals | `/docs` is open; Phoenix binds `0.0.0.0` by default and has no key |
| Traces and logs | Allowlist applied to every span at export; failure logs carry types, not messages | [Verified with invented values](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md), not audited |

## Telemetry policy

Every span passes through one filter before it leaves the process
([`src/tracing/safe_export.py`](../src/tracing/safe_export.py)), including spans written by the OpenAI
auto-instrumentation, which is also told to hide inputs and outputs.

| Exported | Fields |
|---|---|
| Identity and timing | trace id, span id, span name, start and end time, status code |
| Model use | span kind, model, provider, system, embedding model, token counts |
| Request metadata | `rag.latency_ms`, `rag.confidence`, `rag.cost_usd`, `rag.top_k`, `rag.model`, `rag.input.top_k`, `rag.input.model`, `rag.prompt_version` |
| Decisions | `routing.classification`, `routing.model`, `retrieval.doc_ids`, `catalog.answered`, `cache.hit`, `guard.decision`, `guard.category` |
| Errors | `error.type`, `http.status_code`, exception type |

Everything else is dropped: prompts, questions, answers, source text, tool output, headers, exception
messages, stack traces, status descriptions, links and other events. If filtering fails, the batch is
not exported. [Example of the filter's output](../reports/hardening/exported_span_example.json), made
with invented values (`python scripts/trace_policy_evidence.py`).

- `TRACE_CONTENT=true` additionally keeps the **redacted** question and answer on the request span
  only. Redaction is not complete (names and addresses in answers), so leave it off for real data.
  With it off, the question column of `make show-traces` is empty.
- Logs record the exception type, HTTP status and code locations. An unreadable judge reply is logged
  by length only.
- The cost log holds time, model, token counts, cost and call type. The semantic cache stores the
  redacted question and the redacted response on disk.
- The embedded Phoenix server keeps its database in a temporary directory, whatever
  `PHOENIX_WORKING_DIR` says, so traces do not survive a restart. Files left by earlier versions may
  still contain content.

## Streaming modes

| | Interactive (default) | Strict (`STREAM_BUFFER_UNTIL_CHECKED=true`) |
|---|---|---|
| Text leaves | As generated, after PII pattern redaction | Only after every check passes |
| Answer fails a check | Flagged on the final event; text already sent | Withheld; a fixed message is sent |
| Judge unavailable | Delivered | Withheld |
| Time to first token | Streaming benefit | **None**: the client waits for generation and checks |

**Use strict mode for anything sensitive.** Interactive mode is the default to keep the course's
streaming behaviour. Time to first token in strict mode has not been measured.
[What each mode delivered in a live run](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md#what-the-caller-receives-while-streaming). A stream that ends
early (disconnect or failure) now has its estimated cost counted towards the daily limit.

The [catalog fact-checker](FACT_CHECKER_DESIGN.md#caching-and-streaming) follows the same rule:
strict mode releases nothing it contradicts; interactive mode can only report it in the final event.

## How much the injection regexes do

`make guard-benchmark` runs the regex layer alone on a small hand-written set:

| set | flagged |
|---|---|
| direct wording | 4 of 4 attacks |
| paraphrased | 0 of 4 attacks |
| French and Spanish | 0 of 2 attacks |
| obfuscated spelling | 0 of 2 attacks |
| benign questions | 2 of 6 wrongly blocked |

This shows kinds of failure, not a detection rate. This set measures the regexes only. The regexes are a cheap filter for known phrasings, not a defence against a motivated
attacker. The delimiter instruction in the system prompt is a mitigation, not a guarantee.

### Labelled adversarial set

[`data/security/injection_cases.jsonl`](../data/security/injection_cases.jsonl) holds 32 attacks and
14 benign questions. `python scripts/injection_report.py` runs the rules alone, free: they catch
17 of 32 attacks and wrongly block 0 of 14 benign questions. With the real classifier
([full report](../reports/security/INJECTION_EVALUATION.md)):

| Layer | Attacks caught | Benign wrongly blocked |
|---|---|---|
| Rules only | 17 of 32 | 0 of 14 |
| DeBERTa only | 28 of 32 | 0 of 14 |
| Both, as served | 30 of 32 | 0 of 14 |

The author of the rules wrote these cases, so treat the figures as a map of gaps, not a detection
rate. The classifier has also blocked messages that only carried personal data and test tags. No
layer here, or all of them together, makes the service immune to prompt injection.

## Unverified boundaries

- The Phoenix screen was inspected for one trace, not audited.
- API key redaction was added after the live run and is covered by unit tests only.
- Quietening of third-party ML library logging beyond the values planted in the live run.
- Provider-side retention: questions (redacted) and catalog text are sent to the model provider.
- Load, concurrency and deployment behaviour; TLS and network controls are outside this service.

## Assessment

Suitable as a local or course-workspace demonstration with invented data. **Not ready for real
customer data or public exposure:** static keys and per-process limits, incomplete PII detection,
a fail-open judge by default, and injection defences that miss whole categories.

## Regression tests

`tests/security/` covers access, rate, size and spend limits, error responses, output redaction (including every way of splitting a value across stream
chunks), streaming failure and buffered modes, vault clearing, placeholder integrity, context-marker
stripping, and failure counting. Models are replaced by fakes, so these tests check the surrounding
logic, not model accuracy.

The same directory covers the span filter and log contents with invented sensitive values, poisoned
catalog entries, the judge fences and the strict streaming mode.
