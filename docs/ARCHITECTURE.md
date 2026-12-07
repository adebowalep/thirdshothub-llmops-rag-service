# Architecture

The diagram is in the [README](../README.md#architecture).

## Request path (`POST /query`)

| Stage | Code | Notes |
|---|---|---|
| Injection check | `src/guardrails/llm_guard/input_guards.py` | Regex first, DeBERTa on a miss; a hit makes no LLM call |
| Input PII redaction | same file | Everything downstream sees the redacted question |
| Cache lookup | `src/cache/semantic.py`, `guard.py` | Hit returns early |
| Classification | `src/gateway/classifier.py` | `gpt-4o-mini`; failures route to the larger model |
| Retrieval | `src/rag/retriever.py` | Cosine search, one chunk per product |
| Generation | `src/rag/generator.py`, `prompts/rag_system.j2` | Context framed as data |
| Output checks | `src/guardrails/llm_judge/`, `llm_guard/output_guards.py` | Groundedness, then off-topic |
| Output redaction | `src/guardrails/redaction.py` | Answer and source text |
| Cache store | `src/cache/semantic.py` | Only answers that passed |

Handlers are plain `def`, so FastAPI runs them in a thread pool. The local guard models are shared
and protected by locks, so model inference is serialised while API calls overlap.

`src/gateway/routes.py` composes these stages inline. `src/guardrails/wrapper.py` and
`src/cache/wrapper.py` are the starter's standalone wrappers, used by tests; they do **not** include
output redaction.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | none | Never commit it |
| `OPENAI_BASE_URL` | Vocareum URL in `.env.example` | Empty means api.openai.com |
| `MODEL_SIMPLE` / `MODEL_COMPLEX` | `gpt-4o-mini` / `gpt-4o` | Routing tiers |
| `MODEL_BUDGET` | empty (off) | Optional third tier |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Retrieval and cache |
| `OPENAI_TIMEOUT_S` | 60 | Per request; the SDK still retries |
| `JUDGE_FAIL_CLOSED` | false | Block when the judge fails |
| `STREAM_BUFFER_UNTIL_CHECKED` | false | Send nothing until output checks pass |
| `TRACING_BACKEND` | `phoenix` | `none` disables tracing |
| `PHOENIX_HOST` | `0.0.0.0` | Set `127.0.0.1` on a shared host |
| `COST_LOG_PATH` | `data/cost_log.jsonl` | Runtime file, git-ignored |

## API

| Endpoint | Description |
|---|---|
| `POST /query` | `{question, top_k=5}` → `answer, sources[], confidence, model, tokens, cost_usd, cached, trace_id, blocked_by` |
| `POST /query/stream` | Server-Sent Events: `token` events, then `done` or `error` |
| `GET /cost-dashboard` | Cost by model and call type |
| `GET /metrics` | Process-local counters |
| `GET /health` | Liveness only |

`blocked_by` carries a block reason, or `pii_redacted: …` (question) and
`output_pii_redacted: …` (answer or sources) notes on an answer that was returned.

## Repository layout

```
src/          gateway, rag, vectordb, guardrails, cache, cost, tracing,
              evaluation, ingestion, optimization, metrics.py, spans.py
prompts/      Jinja2 templates
data/         products, inbox, demo files, golden set and relevance labels
scripts/      load, evaluate, analyse and experiment entry points
migration/    course-workspace runbook and evidence tooling
tests/        mirrors src/; capstone/ and security/ for later additions
reports/      evaluation outputs
evidence/     captured live runs
docs/         this documentation
```

## How to Extend Each Layer

| If you want to… | Edit | Notes |
|---|---|---|
| Add a new product to the seed corpus | `data/products/*.json` then `make load-data` | Fields required: `product_id`, `name`, `category`, `brand`, `price`, `description`, `specifications` (object), `care_instructions`. |
| Auto-ingest products at runtime | Drop a JSON in `data/inbox/` while `make serve` is running | Malformed files move to `data/inbox/failed/<name>.error.txt`. Files over 256 KB are rejected. |
| Add a new LLM and price | `src/pricing.py::MODEL_PRICING` then refer to it from `.env` (`MODEL_COMPLEX` / `MODEL_SIMPLE`) | Pricing is USD per 1M tokens, `(input_price, output_price)`. |
| Tune the simple/complex routing prompt | `prompts/classifier.j2` | Returns JSON `{"classification": "simple"\|"complex"}` (plus `budget` when `MODEL_BUDGET` is set). Bad JSON falls through to `complex` (the safe-but-pricier default). |
| Block a new prompt-injection pattern | `src/guardrails/input_guards.py::INJECTION_PATTERNS` | Append a `re.compile(...)`. The handler short-circuits to `_safe_response` on first match. |
| Add a new PII type | `src/guardrails/input_guards.py::PII_PATTERNS` and `PII_REDACTIONS` | The redacted question flows to LLM, cache, and traces — not the raw value. |
| Tune cache similarity threshold | `src/cache/semantic.py::lookup` `threshold` arg, called from `routes.py` (default 0.85) | Lower threshold = more hits, more risk of returning a wrong-but-similar cached answer. |
| Adjust cache TTL | `src/cache/semantic.py::store` `ttl_s` arg (default 3600s) | Set to 0 to never expire. |
| Change the hallucination check | `src/guardrails/llm_judge/output_guards.py`, `prompts/judge.j2` | Output guards run after `route_query` and before redaction and `cache_store`. A flagged response never enters the cache. |
| Customize the system prompt | `prompts/rag_system.j2` | The `{{ contexts }}` placeholder is wrapped in `<<<BEGIN_CONTEXT>>>` markers — see [SECURITY.md](SECURITY.md). |
| Add a new RAGAS metric | `src/evaluation/run_eval.py::DEFAULT_METRICS` | Pin RAGAS releases (`ragas==0.4.3`); 0.x patches break occasionally. |

## Glossary

A few terms used in source comments that aren't course terminology:

- **`route_query`** — the un-wrapped gateway call (no guards, no cache). Used directly by the cache wrapper and indirectly via the composed HTTP handler.
- **`guarded_route_query`** — the standalone wrapper from `src/guardrails/wrapper.py` that demonstrates the guard pattern in isolation. The composed HTTP handler in `src/gateway/routes.py` reproduces the same wiring inline so the request flow is visible at the boundary; the standalone wrapper remains for tests and module-by-module exploration.
- **`cached_route_query`** — same idea for the cache: standalone wrapper in `src/cache/wrapper.py`; the production path composes it inline.
- **`traced_pipeline`** — `run_pipeline` instrumented by Phoenix (or a no-op when `TRACING_BACKEND=none`). The HTTP handler calls this via `route_query`.
- **Forward-dependency rule** — packages in `src/` may only import from packages earlier in the curriculum order. Enforced by `tests/integration/test_dependency_graph.py`. Violations need an explicit, documented exception entry.

---

## Dependency Notes

A couple of pins in `pyproject.toml` are non-obvious and worth flagging:

- **`arize-phoenix>=13.21,<14`** + **`arize-phoenix-evals<3`** — Phoenix 14
  pulls in `authlib>=1.7` → `joserfc>=1.6` → `cryptography>=45.0.1`, which
  collides with `llm-guard==0.3.16` (current latest on PyPI) — its exact
  pin on `presidio-anonymizer==2.2.358` caps `cryptography<44.1`. There is
  no llm-guard release that fixes this yet. Phoenix 13 also needs the
  pre-restructure `phoenix.evals.models` layout, which only exists in
  `arize-phoenix-evals<3`. **Bump these together when llm-guard releases a
  version that allows newer presidio.**
- **`pytz>=2026.1`** — Phoenix imports `pytz` in `phoenix/datetime_utils.py`
  but doesn't declare it in its package metadata (an upstream packaging
  bug as of arize-phoenix 13.21 / 14.x). Drop this pin once Phoenix
  declares pytz themselves.
- **`openai>=1.30,<3`** — relaxed from the original `<2`. Our usage
  (`OpenAI(...)` constructor, `chat.completions.create`,
  `embeddings.create`, `stream_options`, `response_format`) is stable
  across both majors. The resolver currently lands on openai 1.109
  because llm-guard's `tiktoken` dep transitively pulls it that way.
