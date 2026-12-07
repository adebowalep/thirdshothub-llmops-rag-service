# Security

This is a portfolio service with no authentication. Do not expose it to the internet or send it real
personal data.

## What can go wrong, and what is in place

| Risk | Control | Remaining gap |
|---|---|---|
| Direct prompt injection | 16 regex patterns, then a DeBERTa classifier on a miss | No classifier is complete; see below |
| Indirect injection from catalog text | Context framed as data; marker strings stripped from chunks | The model can still follow instructions written inside the block; the judge prompt interpolates the answer and sources undelimited |
| PII in questions | Regex and NER redaction before LLM, cache and traces | NER misses things; regexes check format only |
| PII in answers | Structural patterns removed from answers, source text, streamed tokens and judge reasons | Names and postal addresses are not scanned, because NER would also redact product names such as "Ben Johns" |
| Unsupported answers | LLM judge | Fails open unless `JUDGE_FAIL_CLOSED=true`; has produced a wrong rejection |
| Unsupported streamed answers | Verdict on the final event | Text is already delivered unless `STREAM_BUFFER_UNTIL_CHECKED=true` |
| Cost abuse | 4,000 character and `top_k` limits | No rate limit or spend ceiling |
| Secret leakage | `.env` is git-ignored; preflight and packaging scan for key patterns | No server-side secret scanning is configured by this repository |
| Information exposure | `/metrics` holds counts only | `/cost-dashboard` and `/metrics` are open; Phoenix binds `0.0.0.0` by default |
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

`tests/security/` covers output redaction (including every way of splitting a value across stream
chunks), streaming failure and buffered modes, vault clearing, placeholder integrity, context-marker
stripping, and failure counting. Models are replaced by fakes, so these tests check the surrounding
logic, not model accuracy.
