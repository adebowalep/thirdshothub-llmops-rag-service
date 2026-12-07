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
| Indirect injection from catalog text | Context framed as data; marker strings stripped from chunks | The model can still follow instructions written inside the block; the judge prompt interpolates the answer and sources undelimited |
| PII in questions | Regex and NER redaction before LLM, cache and traces | NER misses things; regexes check format only |
| PII in answers | Structural patterns removed from answers, source text, streamed tokens and judge reasons | Names and postal addresses are not scanned, because NER would also redact product names such as "Ben Johns" |
| Unsupported answers | LLM judge; lists and superlatives come from catalog records; unverified answers are not cached | Fails open unless `JUDGE_FAIL_CLOSED=true`; has produced a wrong rejection |
| Unsupported streamed answers | Verdict on the final event | Text is already delivered unless `STREAM_BUFFER_UNTIL_CHECKED=true` |
| Cost abuse | Keys, rate limit, size limits, daily ceiling | See above |
| Accidental deletion | Explicit delete events; guarded reconciliation | Anyone who can write to `data/inbox` can change the catalog |
| Secret leakage | `.env` is git-ignored; preflight and packaging scan for key patterns | No server-side secret scanning is configured by this repository |
| Information exposure | `/metrics` and `/cost-dashboard` need access; structured errors hide internals | `/docs` is open; Phoenix binds `0.0.0.0` by default and has no key |
| Traces | Spans created by this code use the redacted question | The OpenAI auto-instrumentation records model responses as returned, **before** output redaction |

## How much the injection regexes do

`make guard-benchmark` runs the regex layer alone on a small hand-written set:

| set | flagged |
|---|---|
| direct wording | 4 of 4 attacks |
| paraphrased | 0 of 4 attacks |
| French and Spanish | 0 of 2 attacks |
| obfuscated spelling | 0 of 2 attacks |
| benign questions | 2 of 6 wrongly blocked |

This shows kinds of failure, not a detection rate. The DeBERTa layer behind it was not measured on
this set. The regexes are a cheap filter for known phrasings, not a defence against a motivated
attacker. The delimiter instruction in the system prompt is a mitigation, not a guarantee.

## Regression tests

`tests/security/` covers access, rate, size and spend limits, error responses, output redaction (including every way of splitting a value across stream
chunks), streaming failure and buffered modes, vault clearing, placeholder integrity, context-marker
stripping, and failure counting. Models are replaced by fakes, so these tests check the surrounding
logic, not model accuracy.
