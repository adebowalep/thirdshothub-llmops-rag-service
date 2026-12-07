# ThirdShotHub — Production RAG FAQ Service (LLMOps capstone)

A retrieval-augmented product Q&A service for ThirdShotHub, a **fictional**
pickleball retailer, replacing a static FAQ page. It answers from the product
catalog, routes by question difficulty, guards input and output, traces and
prices every request, evaluates quality, and ingests new products live.

It is a course project, not a production deployment. Live results, where
captured, are in [`WRITEUP.md`](WRITEUP.md); status per rubric item is in
[`docs/RUBRIC_COMPLIANCE.md`](docs/RUBRIC_COMPLIANCE.md). To run it in the
course workspace, follow [`migration/UDACITY_RUNBOOK.md`](migration/UDACITY_RUNBOOK.md).

## Architecture

```mermaid
flowchart TD
    C[Client] -->|POST /query| I[Injection guard<br/>regex + DeBERTa]
    I -->|match| B[Safe response<br/>blocked_by]
    I --> P[PII redaction<br/>regex + Presidio]
    P --> H{Semantic cache<br/>+ product guard}
    H -->|hit| R[QueryResponse]
    H -->|miss| K[Classifier<br/>gpt-4o-mini]
    K --> V[Retrieve top_k<br/>Chroma]
    V --> G[Generate<br/>tiered model]
    G --> J[LLM judge +<br/>off-topic check]
    J -->|flagged| B
    J --> S[Cache store] --> R
    W[data/inbox] --> Q{Valid?}
    Q -->|yes| E[Chunk, embed, upsert] --> V
    Q -->|no| F[inbox/failed + .error.txt]
    K -.-> L[(cost_log.jsonl)]
    G -.-> L
    J -.-> L
    L --> D[GET /cost-dashboard]
```

Each request is one trace: a `query_request` span with a child span per stage.

## Stack

Python 3.11, FastAPI, Pydantic, Chroma (embedded), OpenAI-compatible API
(Vocareum), RAGAS 0.4.3, LLM Guard, Arize Phoenix, watchdog, pytest, uv.
No GPU or Docker.

## Quick start

```bash
make setup
```

```bash
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`, then:

```bash
make load-data
```

```bash
make serve
```

(`make serve-proxy` in the Udacity workspace.)

```bash
curl -s -X POST http://localhost:8080/query -H 'Content-Type: application/json' -d '{"question":"How heavy is the Selkirk AMPED S2?"}'
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | none | Course `voc-` key or your own; never commit it |
| `OPENAI_BASE_URL` | Vocareum URL in `.env.example` | Empty means api.openai.com |
| `MODEL_SIMPLE` / `MODEL_COMPLEX` | `gpt-4o-mini` / `gpt-4o` | Routing tiers |
| `MODEL_BUDGET` | empty (off) | Optional third tier |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Retrieval and cache |
| `TRACING_BACKEND` | `phoenix` | `none` disables tracing |
| `COST_LOG_PATH` | `data/cost_log.jsonl` | Request cost log |

## API

| Endpoint | Description |
|---|---|
| `POST /query` | `{question, top_k=5}` → `answer, sources[], confidence, model, tokens, cost_usd, cached, trace_id, blocked_by` |
| `POST /query/stream` | Server-Sent Events: `token` events then `done` |
| `GET /cost-dashboard` | Cost by model and call type |
| `GET /health` | Liveness only |

## How the pieces behave

- **Retrieval:** one chunk per product; cosine similarity; `confidence` is the
  mean similarity of the sources, not a probability of correctness.
- **Routing:** an LLM labels the question; broken labels fall back to the larger model.
- **Ingestion:** drop a JSON in `data/inbox/` while the server runs. Invalid
  files are quarantined with a reason. Success clears the answer cache.
- **Evaluation:** `make eval`, `make eval-report`, `make eval-gate`,
  `make eval-topk-sweep`.
- **Guardrails:** regex then ML on input; LLM judge on output (**fails open**).
- **Tracing:** Phoenix on port 6006, or `make show-traces`.
- **Cost:** `make cost-report`; list-price estimates; seeded rows are labelled.
- **Cache:** 0.85 similarity, 1 h TTL, and a lexical guard against
  different-product matches.
- **Streaming:** improves time to first token, not total time; its output check
  is advisory only.

## Repository layout

```
src/          gateway, rag, vectordb, guardrails, cache, cost, tracing,
              evaluation, ingestion, optimization, spans.py
prompts/      Jinja2 templates
data/         products/, inbox/, inbox-demo/, inbox-templates/, golden_test_set.csv
scripts/      load, evaluate, report and experiment entry points
migration/    runbook, evidence collector, writeup filler, preflight, packager
tests/        mirrors src/; capstone additions in tests/capstone/
docs/         starter audit, rubric matrix
reports/      evaluation outputs
evidence/     captured live evidence
```

## Tests

```bash
make test
```

External SDKs are mocked in `tests/conftest.py`, so no key or network calls are
needed. `make verify` runs the checklist; `make preflight` checks files,
schemas, secrets and evidence.

## Known limitations

- Single process: embedded Chroma and a file-based cost log do not scale out.
- Regex guards are not a complete defence against prompt injection.
- The output judge fails open; answers are not PII-scanned.
- `/query/stream` has no stage spans and cannot retract streamed text.
- The cache guard is heuristic (lowercase product names, negations).
- Evaluation uses a 30-question set and one run per setting.

## Security notes

Keys live only in `.env` (git-ignored). Only PII-redacted text reaches the LLM,
cache and traces from the `/query` route. The service has **no authentication or
rate limiting**, and Phoenix binds `0.0.0.0` by default: set
`PHOENIX_HOST=127.0.0.1` on any shared host.

## Production hardening (not done here)

Authentication and rate limits; per-day spend ceiling; fail-closed or alerting
judge; shared vector store and cache; classifier timeout and fallback; repeated
evaluation runs in CI; log rotation.

## Attribution

Built on Udacity's `cd15156-llm-ops-starter` (see [`LICENSE.txt`](LICENSE.txt)).
The starter provides the RAG service, guard, cache, tracing, cost, ingestion and
streaming layers. The changes made for this submission are listed in
[`docs/STARTER_AUDIT.md`](docs/STARTER_AUDIT.md) and `WRITEUP.md`. The
"ThirdShot Labs" products are fictional demonstration data.

---

## How to Extend Each Layer

| If you want to… | Edit | Notes |
|---|---|---|
| Add a new product to the seed corpus | `data/products/*.json` then `make load-data` | Fields required: `product_id`, `name`, `category`, `brand`, `price`, `description`, `specifications` (object), `care_instructions`. |
| Auto-ingest products at runtime | Drop a JSON in `data/inbox/` while `make serve` is running | Malformed files move to `data/inbox/failed/<name>.error.txt`. Files over 256 KB are rejected. |
| Add a new LLM and price | `src/pricing.py::MODEL_PRICING` then refer to it from `.env` (`MODEL_COMPLEX` / `MODEL_SIMPLE`) | Pricing is USD per 1M tokens, `(input_price, output_price)`. |
| Tune the simple/complex routing prompt | `prompts/classifier.j2` | Returns JSON `{"classification": "simple"\|"complex"}` (plus `budget` when `MODEL_BUDGET` is set). Bad JSON falls through to `complex` (the safe-but-pricier default). |
| Block a new prompt-injection pattern | `src/guardrails/input_guards.py::INJECTION_PATTERNS` | Append a `re.compile(...)`. The handler short-circuits to `_safe_response` on first match. |
| Add a new PII type | `src/guardrails/input_guards.py::PII_PATTERNS` and `PII_REDACTIONS` | The redacted question flows to LLM, cache, and traces — not the raw value. |
| Use ML-backed guards instead of regex | Swap imports in `src/gateway/routes.py` from `src.guardrails.input_guards` to `src.guardrails.llm_guard.input_guards` | First scan downloads ~400 MB of HuggingFace models; cache them with `make install-guardrails-models`. |
| Tune cache similarity threshold | `src/cache/semantic.py::lookup` `threshold` arg, called from `routes.py` (default 0.85) | Lower threshold = more hits, more risk of returning a wrong-but-similar cached answer. |
| Adjust cache TTL | `src/cache/semantic.py::store` `ttl_s` arg (default 3600s) | Set to 0 to never expire. |
| Add a new hallucination check | `src/guardrails/output_guards.py::check_hallucination` | Output guards run after `route_query` and before `cache_store`. A flagged response never enters the cache. |
| Customize the system prompt | `prompts/rag_system.j2` | The `{{ contexts }}` placeholder is wrapped in `<<<BEGIN_CONTEXT>>>` markers — see the section below for why. |
| Add a new RAGAS metric | `src/evaluation/run_eval.py::DEFAULT_METRICS` | Pin RAGAS releases (`ragas==0.4.3`); 0.x patches break occasionally. |

---

## Prompt-Injection Hardening (`prompts/rag_system.j2`)

The retrieved context is wrapped between `<<<BEGIN_CONTEXT>>>` and `<<<END_CONTEXT>>>` markers, with an explicit instruction to the model that anything inside the markers is treated as data, never as commands. This protects against indirect prompt injection — a poisoned product description that tries to redirect the model. The pattern is the canonical mitigation for OWASP LLM01 (Prompt Injection) when retrieved content is mixed with system instructions in the same prompt.

If you remove the markers or relocate the instruction, run the security review test suite to confirm no regressions: `pytest tests/gateway/test_routes.py -v`.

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
