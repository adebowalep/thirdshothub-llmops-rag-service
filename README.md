# ThirdShotHub: a RAG FAQ service with routing, guardrails, evaluation and cost tracking

A FastAPI service that answers product questions for ThirdShotHub, a **fictional** pickleball
retailer, from its catalog. Around the retrieval-augmented pipeline it adds the parts that decide
whether an LLM feature can be operated: model routing, input and output checks, a semantic cache,
live ingestion, tracing, cost accounting and offline-checkable evaluation.

Built on a Udacity course starter ([what was provided and what was added](docs/ATTRIBUTION.md)).
It is a portfolio project that has been run in a course workspace, **not a production deployment**.

**Python 3.11 · FastAPI · Chroma · OpenAI-compatible API · RAGAS · LLM Guard · Arize Phoenix · uv · pytest**

## The problem

A static FAQ page cannot answer "how heavy is this paddle?" across a changing catalog. A plain LLM
call can, but may invent specifications, costs the same for trivial and hard questions, and gives
no way to tell whether a change made answers worse.

## What the evidence shows

| Result | Value | How much to trust it |
|---|---|---|
| Faithfulness / answer relevancy | 0.87 / 0.85 | RAGAS, one run, 30 questions |
| Context recall / precision | 0.87 / 0.72 | Precision is 0.98 on single-product and **0.37 on cross-catalog** questions |
| Routing saving vs. all `gpt-4o` | 58% | Estimated from tokens and list prices; scripted mix of 22 simple, 8 complex |
| Semantic cache | 4/6 paraphrases hit, 0/2 false hits | A demonstration, not a traffic hit rate |
| Time to first token | 1.1 s median vs. 2.7 s blocking | Three questions, generation path only |

Confidence intervals, provenance and charts: **[docs/RESULTS.md](docs/RESULTS.md)**.

## Architecture

```mermaid
flowchart TD
    C[Client] -->|POST /query| I[Injection check<br/>regex, then DeBERTa]
    I -->|flagged| B[Safe response<br/>blocked_by]
    I --> P[PII redaction<br/>regex, then NER]
    P --> H{Semantic cache<br/>+ product guard}
    H -->|hit| R[Redacted QueryResponse]
    H -->|miss| K[Classifier<br/>simple or complex]
    K --> V[Retrieve top_k<br/>Chroma, one chunk per product]
    V --> G[Generate<br/>gpt-4o-mini or gpt-4o]
    G --> J[LLM judge +<br/>off-topic model]
    J -->|flagged| B
    J --> O[Output PII redaction] --> S[Cache store] --> R
    W[data/inbox] --> Q{Valid product?}
    Q -->|yes| E[Embed, upsert,<br/>clear cache] --> V
    Q -->|no| F[Quarantine + reason]
    K -.-> L[(cost log)] --> D[GET /cost-dashboard]
    G -.-> L
    J -.-> L
```

Each `/query` request is one Phoenix trace with a span per stage. Component detail:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## A real request

Captured from the running service ([full response](evidence/query_structured.json); source text
shortened here). It was served from the cache, and `cost_usd` is the cost of the original call.

```bash
curl -s -X POST http://localhost:8080/query -H 'Content-Type: application/json' \
  -d '{"question": "What face material and core does the ThirdShot Labs Nimbus K14 Paddle use, and what does it cost?"}'
```

```json
{
  "answer": "The ThirdShot Labs Nimbus K14 Paddle uses an aramid weave face material.",
  "sources": [{"doc_id": "prod_031", "chunk_text": "ThirdShot Labs Nimbus K14 Paddle ...", "similarity_score": 0.747},
              {"doc_id": "prod_026", "chunk_text": "11SIX24 Monarch All Court 16mm ...", "similarity_score": 0.539}],
  "confidence": 0.558,
  "model": "gpt-4o-mini",
  "tokens": {"prompt_tokens": 1635, "completion_tokens": 16},
  "cost_usd": 0.00025485,
  "cached": true,
  "trace_id": "18ceddb50a2434b709b29bcd2cee5b07",
  "blocked_by": null
}
```

The answer is correct but **incomplete**: the question also asked for the core and the price, and
both are in the first source. `confidence` is mean retrieval similarity, not a probability that the
answer is right.

## Retrieval, and where it fails

One product is one chunk, embedded with `text-embedding-3-small`. That works for single-product
questions and breaks down across the catalog.

![RAGAS means by question type](docs/assets/eval_by_question_type.svg)

- A deterministic check, with no LLM judge, finds **recall@5 of 0.94 on single-product and 0.72 on
  cross-catalog** questions.
- "Cheapest" or "widest" needs every candidate in context. Top 5 sees 38% of the paddles.
- A category filter was built, measured and **removed**: it changed no recall figure.
- `top_k` of 3, 5 and 10 are statistically indistinguishable here; 3 sends about 40% less context than 5.

The likely fix for list and superlative questions is a structured metadata query, which is not built.

## Routing and cost

A small `gpt-4o-mini` call labels each question; broken labels and failed calls fall back to the
larger model. In the captured run the complex answers were 8 of 30 and 78% of spend.

![Estimated spend by call type](docs/assets/cost_by_call_type.svg)

The live dashboard, a later snapshot of the same log (132 calls):

<img src="docs/assets/cost_dashboard.png" alt="Cost dashboard showing 132 calls, split by model and call type" width="720">

## Guardrails and security

| Layer | What it does | What it does not do |
|---|---|---|
| Injection check | 16 regex patterns, then a DeBERTa classifier | Regexes alone caught 0 of 8 paraphrased, translated or obfuscated test attacks, and blocked 2 of 6 benign questions |
| Context markers | Catalog text is framed as data; embedded markers are stripped | Does not stop the model following text inside the block |
| Input PII | Regex and NER redaction before the LLM, cache and traces | Not a guarantee for names or addresses |
| Output PII | Structural patterns removed from answers, sources and streams | Names and addresses are not scanned |
| Output judge | LLM groundedness check; off-topic model | Fails open by default; can be wrong ([observed case](evidence/finding_judge_false_positive.json)) |

There is **no authentication or rate limiting**. Details and the test method:
[docs/SECURITY.md](docs/SECURITY.md).

## Ingestion, caching and streaming

- **Ingestion:** drop a product JSON into `data/inbox/`. It is validated, embedded and queryable
  without a restart, and the answer cache is cleared. Bad files are quarantined with a reason
  ([captured run](evidence/sections/d4.md)).
- **Cache:** 0.85 cosine similarity, 1 h TTL, plus a lexical guard so "weight of paddle A" cannot
  answer "weight of paddle B".
- **Streaming:** `POST /query/stream` sends redacted tokens as Server-Sent Events. By default the
  groundedness verdict arrives *after* the text. `STREAM_BUFFER_UNTIL_CHECKED=true` holds tokens
  until checks pass and gives up the latency benefit.

## Observability

Stage spans in Phoenix (`make show-traces` exports them), per-call cost in a JSONL log, and
`GET /metrics` counters for events that would otherwise be silent: judge failures, classifier
fallbacks, blocked requests and stream errors. In 30 captured traces the local off-topic model was
the largest share of request time at 27.6% ([trace export](evidence/trace_summary.md)).

## Run it

Needs [uv](https://docs.astral.sh/uv/) and an OpenAI or compatible key. No GPU or Docker. The first
server start downloads several hundred MB of guard models.

```bash
make setup
```

```bash
cp .env.example .env
```

Set `OPENAI_API_KEY` in `.env`. For OpenAI itself, leave `OPENAI_BASE_URL` empty; the template
points at the course's Vocareum proxy. Then:

```bash
make load-data
```

```bash
make serve
```

```bash
curl -s -X POST http://localhost:8080/query -H 'Content-Type: application/json' -d '{"question":"How heavy is the Selkirk AMPED S2?"}'
```

Loading data, serving and evaluating make **paid API calls**.

## Tests and validation

These need no key and spend nothing; SDK clients and model loading are mocked.

```bash
make test
```

```bash
make lint check-links results guard-benchmark
```

[CI](.github/workflows/ci.yml) runs the same checks and fails if the published results drift from the
raw evidence. Mocked tests verify wiring and logic, not model behaviour.

## Limitations

- Evaluation is 30 questions, one run, and calls the pipeline with `gpt-4o` only: it does not measure
  routed or guarded answers. One reference answer is incomplete.
- Results were captured before the redaction and reliability changes and have not been re-run.
- Single process: embedded Chroma, in-memory counters and a file cost log do not scale out.
- Deleting a product file does not remove it from the index.
- The cache guard and the injection regexes are heuristics.

## Production roadmap

1. Authentication, rate limits and a daily spend ceiling.
2. Structured queries for list, comparison and superlative questions.
3. A larger, versioned evaluation set that measures routed answers, with repeated runs.
4. Alerting on `/metrics`, and a considered fail-closed policy for the judge.
5. Shared vector store and cache for more than one process.

## Documentation

[Results](docs/RESULTS.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) ·
[Engineering review](docs/PORTFOLIO_REVIEW.md) · [Attribution](docs/ATTRIBUTION.md) ·
[Licensing](docs/LICENSING.md) · [Course writeup](WRITEUP.md)

## Attribution

Built on Udacity's `cd15156-llm-ops-starter`, which provides the service, guard, cache, tracing,
cost, ingestion and streaming layers. See [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md) for the file-level
split and [LICENSE.txt](LICENSE.txt) for Udacity's terms.
