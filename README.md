# ThirdShotHub — Production-Style RAG & LLMOps Platform

**A product Q&A service for a fictional e-commerce store, with retrieval-augmented generation,
cost-aware model routing, scripted RAGAS evaluation, layered safety checks, semantic caching and
stage-level tracing.**

[![Python 3.11](https://img.shields.io/badge/Python_3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](https://docs.pydantic.dev)
[![OpenAI API](https://img.shields.io/badge/OpenAI_API-412991?style=for-the-badge)](https://platform.openai.com/docs)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-5B4FE9?style=for-the-badge)](https://docs.trychroma.com)
[![Hugging Face](https://img.shields.io/badge/Hugging_Face-B8860B?style=for-the-badge&logo=huggingface&logoColor=white)](https://huggingface.co)

[![RAGAS](https://img.shields.io/badge/RAGAS-2F6F4E?style=for-the-badge)](https://docs.ragas.io)
[![Arize Phoenix](https://img.shields.io/badge/Arize_Phoenix-C2410C?style=for-the-badge)](https://arize.com/docs/phoenix)
[![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-425CC7?style=for-the-badge&logo=opentelemetry&logoColor=white)](https://opentelemetry.io)
[![LLM Guard](https://img.shields.io/badge/LLM_Guard-374151?style=for-the-badge)](https://protectai.github.io/llm-guard/)
[![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)](https://docs.pytest.org)
[![uv](https://img.shields.io/badge/uv-5C2D91?style=for-the-badge&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)

[![CI](https://github.com/adebowalep/thirdshothub-llmops-rag-service/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/adebowalep/thirdshothub-llmops-rag-service/actions/workflows/ci.yml)

## Overview

Customers ask ThirdShotHub, a **fictional** pickleball retailer, things like "which of these two
paddles is easier on my arm?". The service answers from the product catalog and returns the source
passages with every answer. The engineering work is in what surrounds the model call:

| Challenge | How it is handled |
|---|---|
| Answers must come from the catalog | Retrieval over Chroma, sources returned, an LLM groundedness judge |
| Easy and hard questions should not cost the same | A classifier routes to `gpt-4o-mini` or `gpt-4o` |
| Unsafe input and leaked personal data | Injection checks, PII redaction on input and output |
| Knowing whether quality changed | RAGAS scores, a retrieval benchmark, regression floors |
| Seeing what a request did and cost | Phoenix spans per stage, a cost log and dashboard, failure counters |

**Scope.** Built on a Udacity course starter, which supplies the core service. Added in this
repository: output redaction and streaming safety, concurrency and failure handling, stage-level
tracing, ingestion validation, a cache guard against wrong-product hits, evaluation analysis and CI.
[File-level attribution](docs/ATTRIBUTION.md). It is a portfolio project run in a course workspace,
**not a production deployment**.

## Engineering highlights

| Result | Value | Basis |
|---|---|---|
| RAGAS faithfulness | **0.87** (95% CI 0.78–0.95) | Measured with real API calls on retrieval and generation: one run, 30 questions, `gpt-4o` |
| RAGAS answer relevancy | **0.85** (95% CI 0.77–0.91) | Same run |
| RAGAS context precision | **0.72**: 0.98 single-product, 0.37 cross-catalog | Same run; the main weakness |
| Routing cost saving vs. all `gpt-4o` | **58%** | Estimate from logged tokens × list price; 30 scripted questions |
| Time to first token | **1.1 s** streaming vs. 2.7 s blocking | Median of 3 single trials, generation path only |
| Automated tests | **381 passing** in CI | SDKs and models are mocked: they test logic, not model quality |

Full tables and sources: **[results and provenance](docs/RESULTS.md)**. CI fails if that report drifts
from the raw evidence. The measurements predate the latest safety changes and have not been re-run.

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

## Example request and response

A comparison question, routed to `gpt-4o`, captured from the running service
([full JSON](evidence/routing_complex.json)).

```bash
curl -s -X POST http://localhost:8080/query -H 'Content-Type: application/json' \
  -d '{"question": "Compare the Selkirk Vanguard Power Air and the JOOLA Hyperion CFS 16 for a player with arm fatigue who wants tournament-grade power."}'
```

The `answer` field, verbatim:

> For a player dealing with arm fatigue and seeking tournament-grade power, comparing the Selkirk Vanguard Power Air and the JOOLA Hyperion CFS 16 involves looking at their respective features:
>
> **Selkirk Vanguard Power Air:**
> - **Weight**: 8.4 oz
> - **Core**: Air-injected polypropylene core
> - **Face Material**: QuadFlex 4-layer carbon fiber
> - **Shape**: Elongated
> - **Length/Width**: 16.5 in / 7.375 in
> - **Price**: $249.99 USD
>
> This paddle is engineered for power without sacrificing spin or control, which could be beneficial for a tournament player. However, it's on the heavier side which might not suit someone with arm fatigue.
>
> **JOOLA Hyperion CFS 16:**
> - **Weight**: 8.2 oz
> - **Core**: Reactive honeycomb polymer core
> - **Face Material**: Carbon Friction Surface (CFS)
> - **Shape**: Elongated
> - **Length/Width**: 16.5 in / 7.5 in
> - **Price**: $199.99 USD
>
> This paddle provides maximum spin and power with a lighter weight than the Selkirk option, which might be easier on the arm over long games.
>
> **Considerations:**
> - **Weight**: The JOOLA Hyperion CFS 16 is lighter, which could be preferable for managing arm fatigue.
> - **Power**: Both paddles are designed for high power suitable for tournament play.
>
> Based on weight considerations for arm fatigue, the JOOLA Hyperion CFS 16 might be a slightly better fit given its lighter design.

The `sources` returned with it:

| `doc_id` | product | similarity | used in the answer |
|---|---|---|---|
| `prod_007` | Selkirk Vanguard Power Air | 0.646 | yes |
| `prod_002` | JOOLA Hyperion CFS 16 | 0.588 | yes |
| `prod_001` | Selkirk AMPED S2 | 0.510 | no |
| `prod_027` | JOOLA Ben Johns Perseus 3S 16mm | 0.486 | no |
| `prod_026` | 11SIX24 Monarch All Court 16mm | 0.478 | no |

`model` `gpt-4o` · 1,552 prompt and 351 completion tokens · estimated `cost_usd` 0.00739 · `blocked_by` null

The weights, cores, faces, dimensions and prices match the catalog. The closing recommendation is
the model's judgement from a 0.2 oz weight difference; the catalog says nothing about arm fatigue
for either paddle.

### Where it falls short

Asked *"What face material and core does the ThirdShot Labs Nimbus K14 Paddle use, and what does it
cost?"*, the service replied only *"The ThirdShot Labs Nimbus K14 Paddle uses an aramid weave face
material."* ([captured](evidence/query_structured.json)). The core and price were in the top source.
The answer is grounded but **incomplete**, and the groundedness judge does not check completeness.

## Evaluation and engineering analysis

**Method.** 30 golden questions are run through retrieval and generation and scored by RAGAS with
an LLM judge. A second, judge-free benchmark checks whether the products named in each reference
answer were retrieved. Intervals are bootstrapped; no difference between settings is claimed as
significant.

### Retrieval, and where it fails

One product is one chunk, embedded with `text-embedding-3-small`. That works for single-product
questions and breaks down across the catalog.

<img src="docs/assets/eval_by_question_type.svg" alt="Bar chart of mean RAGAS scores: cross-catalog questions score lower than single-product questions on all four metrics, with context precision at 0.37 against 0.98" width="700">

*Source: [eval_results.json](reports/eval_results.json), one run, top_k=5.*

- A deterministic check, with no LLM judge, finds **recall@5 of 0.94 on single-product and 0.72 on
  cross-catalog** questions.
- "Cheapest" or "widest" needs every candidate in context. Top 5 sees 38% of the paddles.
- A category filter was built, measured and **removed**: it changed no recall figure.
- `top_k` of 3, 5 and 10 are statistically indistinguishable here; 3 sends about 40% less context than 5.

The likely fix for list and superlative questions is a structured metadata query, which is not built.

### Routing and cost

A small `gpt-4o-mini` call labels each question; broken labels and failed calls fall back to the
larger model. In the captured run the complex answers were 8 of 30 and 78% of spend.

<img src="docs/assets/cost_by_call_type.svg" alt="Bar chart of estimated spend over 90 calls: gpt-4o answers 0.0441 dollars, judge 0.0060, simple answers 0.0051, classifier 0.0012" width="700">

*Source: [cost_log_full.jsonl](evidence/cost_log_full.jsonl).*

The live dashboard, a later snapshot of the same log (132 calls):

<img src="docs/assets/cost_dashboard.png" alt="Screenshot of the service cost dashboard: 132 calls, 0.0767 dollars total, broken down by model and by call type" width="720">

*Screenshot of `GET /cost-dashboard` from the course workspace.*

### Guardrails and security

| Layer | What it does | What it does not do |
|---|---|---|
| Injection check | 16 regex patterns, then a DeBERTa classifier | Regexes alone caught 0 of 8 paraphrased, translated or obfuscated test attacks, and blocked 2 of 6 benign questions |
| Context markers | Catalog text is framed as data; embedded markers are stripped | Does not stop the model following text inside the block |
| Input PII | Regex and NER redaction before the LLM, cache and traces | Not a guarantee for names or addresses |
| Output PII | Structural patterns removed from answers, sources and streams | Names and addresses are not scanned |
| Output judge | LLM groundedness check; off-topic model | Fails open by default; can be wrong ([observed case](evidence/finding_judge_false_positive.json)) |

There is **no authentication or rate limiting**. Details and the test method:
[docs/SECURITY.md](docs/SECURITY.md).

### Ingestion, caching and streaming

- **Ingestion:** drop a product JSON into `data/inbox/`. It is validated, embedded and queryable
  without a restart, and the answer cache is cleared. Bad files are quarantined with a reason
  ([captured run](evidence/sections/d4.md)).
- **Cache:** 0.85 cosine similarity, 1 h TTL, plus a lexical guard so "weight of paddle A" cannot
  answer "weight of paddle B". In a small test, 4 of 6 paraphrases hit and neither of
  2 different-question controls did ([table](evidence/cache_experiment.md)).
- **Streaming:** `POST /query/stream` sends redacted tokens as Server-Sent Events. By default the
  groundedness verdict arrives *after* the text. `STREAM_BUFFER_UNTIL_CHECKED=true` holds tokens
  until checks pass and gives up the latency benefit.

### Observability

Stage spans in Phoenix (`make show-traces` exports them), per-call cost in a JSONL log, and
`GET /metrics` counters for events that would otherwise be silent: judge failures, classifier
fallbacks, blocked requests and stream errors. In 30 captured traces the local off-topic model was
the largest share of request time at 27.6% ([trace export](evidence/trace_summary.md)).

## Run it

Needs Git, Make, [uv](https://docs.astral.sh/uv/) and an OpenAI or compatible key. No GPU or Docker. CI installs and tests
on Linux x86_64. **Intel Macs are not supported** by the locked dependencies (no wheels for
`onnxruntime`). The first server start downloads several hundred MB of guard models.

```bash
git clone https://github.com/adebowalep/thirdshothub-llmops-rag-service.git
```

```bash
cd thirdshothub-llmops-rag-service
```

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

Tests need no key and spend nothing; SDK clients and model loading are mocked.

```bash
make test
```

The documentation and evidence checks need only Python 3 (`make lint` also needs uv):

```bash
make lint check-links results guard-benchmark
```

[CI](.github/workflows/ci.yml) runs the same checks and fails if the published results drift from the
raw evidence. Mocked tests verify wiring and logic, not model behaviour.

## Limitations

- Not hosted: there is no public demo.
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
