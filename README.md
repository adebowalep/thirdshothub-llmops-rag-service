# ThirdShotHub — Production-Style RAG & LLMOps Platform

**A product Q&A service for a fictional e-commerce store, with hybrid retrieval, exact catalog
queries, cost-aware model routing, scripted evaluation, layered safety checks, semantic caching and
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
| Answers must come from the catalog | Hybrid retrieval, sources returned, claims checked against product records, an LLM groundedness judge |
| "Cheapest", "under $150" and lists need every product | Exact queries over the catalog, with no model call |
| Answers that skip part of the question | Missing attributes are appended from the catalog |
| A paid endpoint that anyone could call | API keys, rate and size limits, a daily cost ceiling |
| Easy and hard questions should not cost the same | A classifier routes to `gpt-4o-mini` or `gpt-4o` |
| Unsafe input and leaked personal data | Injection checks, PII redaction on input and output |
| Knowing whether quality changed | A 144-question set run through the request path, RAGAS, regression floors |
| Seeing what a request did and cost | Phoenix spans per stage, a cost log and dashboard, failure counters |

**Scope.** Built on a Udacity course starter, which supplies the core service. Added in this
repository: structured catalog queries and hybrid retrieval, completeness checks, catalog fact-checking, catalog
synchronisation, service controls, output redaction and streaming safety, failure handling, tracing,
cache validity checks, the evaluation harness and CI.
[File-level attribution](docs/ATTRIBUTION.md). It is a portfolio project run in a course workspace,
**not a production deployment**.

## Engineering highlights

**Current code, verified offline** (no model calls; [method and limits](docs/EVALUATION.md)):

| Result | Value | Basis |
|---|---|---|
| Exact catalog answers with the expected products | **43 of 43** | Hand-labelled list, filter, superlative and comparison questions, by the same author as the code |
| Questions answered exactly, with no model call | **48 of 144** | This question set, which is list-heavy; not a traffic forecast |
| Wrong cache hits on look-alike questions | **0 of 14**, from 6 of 14 | Worst case: every pair treated as similar |
| Product recall@5 | **0.89**, from 0.84 | Real recorded rankings for 30 questions, rescored with the new retrieval |
| Automated tests | **679 passing** in CI | SDKs and models are mocked: they test logic, not model quality |

**Live before and after** (144 questions, one run each, [details](docs/EVALUATION.md#live-evaluation)):

| Result | Before | After |
|---|---|---|
| Answers containing all required facts | 70 of 87 | **84 of 87** |
| Product recall | 0.87 | **0.96** |
| Mean latency | 8.4 s | **5.2 s** |
| RAGAS faithfulness | 0.92 | 0.95 |
| RAGAS answer relevancy | 0.81 | 0.80 |

Neither RAGAS difference is distinguishable from zero (paired 95% intervals). A first version of the
new code lowered both (0.89 and 0.76); the causes were fixed and the run repeated
([history](docs/EVALUATION.md#third-run-after-the-fixes)). The fixes were written against these
questions. These runs predate the [final hardening](docs/FINAL_HARDENING_AUDIT.md).

**Repeated comparison on 59 other questions** (three runs each,
[details and limits](docs/EVALUATION.md#controlled-comparison)):

| Result | Original | Before hardening | Hardened (current) |
|---|---|---|---|
| Answers containing all required facts | 0.64 | **0.83** | 0.80 |
| Product recall | 0.77 | **0.89** | 0.85 |
| RAGAS faithfulness | 0.85 | **0.92** | 0.91 |
| RAGAS answer relevancy | 0.77 | 0.74 | 0.76 |

The current code gives more complete answers than the original (paired 95% interval +0.05 to +0.29).
The security hardening did **not** improve answers. It withheld more of them; one question is a
confirmed wrong rejection ([investigation](docs/JUDGE_REGRESSION_INVESTIGATION.md)). Same author wrote
the code and questions; labels are unreviewed.

**Safety checks, measured in the course workspace** (small sets written by the same author):

| Check | Result | Basis |
|---|---|---|
| Injection detection, rules plus DeBERTa | **30 of 32** attacks, 0 of 14 benign blocked | [Report](reports/security/INJECTION_EVALUATION.md); not a security benchmark |
| Personal values in Phoenix traces and server log | **None of 6** planted; all 6 with the filter off | [Report](reports/security/PHOENIX_PRIVACY_VERIFICATION.md); fake model |
| Groundedness judge accepting unsupported answers | **About 1 in 3** (0.37 of 19 cases) | [Report](docs/JUDGE_REGRESSION_INVESTIGATION.md#result); weak point, not fixed |

**Earlier implementation, measured with real API calls** (one run, 30 questions, `gpt-4o`):

| Result | Value |
|---|---|
| RAGAS faithfulness | **0.87** (95% CI 0.78–0.95) |
| RAGAS answer relevancy | **0.85** (95% CI 0.77–0.91) |
| RAGAS context precision | **0.72**: 0.98 single-product, 0.37 cross-catalog |
| Routing cost saving vs. all `gpt-4o` | **58%**, estimated from logged tokens × list price |
| Time to first token | **1.1 s** streaming vs. 2.7 s blocking, median of 3 trials |

These golden-set scores have **not** been re-measured on the current code. Sources:
[results and provenance](docs/RESULTS.md).

## Architecture

```mermaid
flowchart TD
    C[Client] -->|POST /query| A[API key, rate<br/>and size limits]
    A --> I[Injection check<br/>regex, then DeBERTa]
    I -->|flagged| B[Safe response<br/>blocked_by]
    I --> P[PII redaction<br/>regex, then NER]
    P --> X{Exact catalog<br/>question?}
    X -->|yes| R[Redacted QueryResponse]
    X -->|no| U[Daily cost ceiling]
    U --> H{Semantic cache<br/>+ validity checks}
    H -->|hit| R
    H -->|miss| K[Classifier<br/>simple or complex]
    K --> V[Hybrid retrieval<br/>search + named products]
    V --> G[Generate<br/>gpt-4o-mini or gpt-4o]
    G --> F{Catalog<br/>fact-checker}
    F -->|contradicted| B
    F -->|fully verified| T[Off-topic model]
    F -->|rest| J[LLM judge]
    J -->|flagged| B
    J --> T
    T -->|flagged| B
    T --> M[Completeness check] --> O[Output PII redaction]
    O -->|verified only| S[Cache store]
    O --> R
    W[data/inbox] --> Q{Valid product or<br/>delete event?}
    Q -->|yes| E[Index + catalog manifest]
    Q -->|no| F[Quarantine + reason]
    E --> X
    E --> V
```

Each `/query` request is one Phoenix trace with a span per stage. Component detail:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Why an LLM judge alone was not enough

The service had an AI "judge" that reads each answer against the retrieved text. In testing it
passed this answer, to the question *"Looking for paddles over 8.35 oz"*:

> there are no paddles listed that weigh over 8.35 oz. The heaviest paddles are:
> **Selkirk Vanguard Power Air**: weighs 8.4 oz …

A [rule-based checker](docs/FACT_CHECKER_DESIGN.md) now compares claims with the product records
first. The same recorded answer is now withheld ([real output](reports/demo/fact_check_scene.txt)):

> From the catalog: Paddles over 8.35 oz: Selkirk Vanguard Power Air: weight 8.4 oz

**It checks:** prices, weights and other listed numbers, shape and category, comparisons,
superlatives, thresholds, lists, counts, "we have none", and unbacked warranty or refund promises.
**It does not check** descriptions, advice, stock or anything missing from the records; those still
go to the judge.

| Measured | Result | Read it as |
|---|---|---|
| 107 prepared answers, checker alone | 47 of 54 false ones blocked, 0 of 53 correct ones blocked | Same author wrote the answers and the checker |
| Same answers, judge alone → checker + judge | False ones let through 17% → 2%; correct ones blocked 28% → 8% | One judge call each, with whole categories as sources; not a live run |
| 314 real answers recorded earlier | 19 would be withheld, all with a real error; 289 left to the judge | Hand-checked, not independently; missed errors not counted |
| 44 answers used while building it | False acceptance 0.37 → 0.00 | Development data, optimistic |

No live run of the service includes the checker. [Comparison](reports/fact_checker/COMPARISON.md) · [Full report](docs/FINAL_EVALUATION_REPORT.md)

## Example request and response

A comparison question, routed to `gpt-4o`, captured from the running service
([full JSON](evidence/routing_complex.json)). It was captured before hybrid retrieval; the current
code would place both named products first in the sources.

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

### Questions answered without a model

Asked *"Which paddles cost less than $150?"*, the service now returns this, built from catalog
records (`model` is `catalog`, `cost_usd` 0). It is checked by the offline tests:

```text
We carry 4 paddles priced under $150:
- 11SIX24 Monarch All Court 16mm: price $99.99
- Paddletek Bantam TS-5: price $114.99
- Selkirk AMPED S2: price $129.99
- HEAD Radical Tour: price $149.99
```

### A failure, and the fix

Asked *"What face material and core does the ThirdShot Labs Nimbus K14 Paddle use, and what does it
cost?"*, the earlier service replied only *"The ThirdShot Labs Nimbus K14 Paddle uses an aramid weave
face material."* ([captured](evidence/query_structured.json)). The core and price were in the top
source: grounded but **incomplete**. The completeness check now appends the two missing values from
the catalog. This is verified on the recorded answer in a test, not with a new live run.

## Evaluation and engineering analysis

**Method.** [144 versioned questions](data/eval/v1/questions.jsonl) go through the real `/query`
handler with fake models, on both the old and new code. Separately, recorded real rankings are
rescored, and live before/after runs with RAGAS were made.
[Full methodology and results](docs/EVALUATION.md).

### Retrieval

Plain top-k search struggled across the catalog in the earlier measurements:

<img src="docs/assets/eval_by_question_type.svg" alt="Bar chart of mean RAGAS scores for the earlier implementation: cross-catalog questions score lower than single-product questions on all four metrics, with context precision at 0.37 against 0.98" width="700">

*Earlier implementation. Source: [eval_results.json](reports/eval_results.json), one run, top_k=5.*

The current design addresses that in three ways:

- **Exact answers** for lists, filters, superlatives and numeric comparisons. The planner is
  rule-based and answers only when it understands every meaningful word; otherwise the model gets
  the question, so a constraint such as "waterproof" is never silently dropped.
- **Named products are always in context**, whatever the similarity ranking says.
- **Category questions get a table of every candidate**, not just the top 5.

A category *filter* had been built, measured and removed earlier: it changed no recall figure.

### Routing and cost

A small `gpt-4o-mini` call labels each model-bound question; broken labels and failed calls fall back to the
larger model. In the captured run the complex answers were 8 of 30 and 78% of spend.

<img src="docs/assets/cost_by_call_type.svg" alt="Bar chart of estimated spend over 90 calls: gpt-4o answers 0.0441 dollars, judge 0.0060, simple answers 0.0051, classifier 0.0012" width="700">

*Source: [cost_log_full.jsonl](evidence/cost_log_full.jsonl).*

The live dashboard, a later snapshot of the same log (132 calls):

<img src="docs/assets/cost_dashboard.png" alt="Screenshot of the service cost dashboard: 132 calls, 0.0767 dollars total, broken down by model and by call type" width="720">

*Screenshot of `GET /cost-dashboard` from the course workspace.*

### Guardrails and security

| Layer | What it does | What it does not do |
|---|---|---|
| Access | API keys; without keys, only direct local requests | Per-process limits; no user accounts |
| Spend | Rate limit and daily ceiling on logged cost | Excludes embeddings; concurrent requests can overshoot |
| Injection check | 16 regex patterns, then a DeBERTa classifier | Misses some encoded and unrelated requests; has blocked messages carrying personal data and test tags |
| Catalog text | Instruction-like products are quarantined; text is framed as data; the model has no tools | Does not stop the model following wording the rules miss |
| Input PII | Regex and NER redaction before the LLM, cache and traces | Not a guarantee for names or addresses |
| Output PII | Structural patterns and recognisable API keys removed from answers, sources and streams | Names and addresses are not scanned |
| Output checks | Prompt-leak check; catalog fact-checker; LLM groundedness judge; off-topic model. Unverified answers are not cached | Checker covers catalog facts only. The judge fails open by default, accepts about 1 in 3 unsupported test answers and rejects some correct ones |

On the labelled set the rules alone catch 17 of 32 attacks, DeBERTa alone 28 and both 30. Details and
limits: [docs/SECURITY.md](docs/SECURITY.md).

### Catalog synchronisation, caching and streaming

- **Ingestion:** drop a product JSON into `data/inbox/` to add or update it, or
  `{"action": "delete", "product_id": "..."}` to remove it. Unchanged products are not re-embedded,
  invalid updates leave the old version live, and files that arrived while the service was down are
  applied at start-up. `make sync-catalog` shows what a full reconciliation would change.
- **Cache:** 0.85 cosine similarity and a 1 h TTL. A hit is rejected if the products, filters,
  direction or requested attributes differ, or the catalog has changed.
- **Streaming:** `POST /query/stream` sends redacted tokens as Server-Sent Events. By default the
  groundedness verdict arrives *after* the text. Strict mode (`STREAM_BUFFER_UNTIL_CHECKED=true`,
  recommended for anything sensitive) holds everything until checks pass, withholds the answer if the
  judge is unavailable, and gives up the latency benefit.

### Observability

Stage spans in Phoenix (`make show-traces` exports them) carry metadata, not text: an allowlist is
applied to every span at export ([telemetry policy](docs/SECURITY.md#telemetry-policy)). Also a
per-call cost JSONL log, and
`GET /metrics` counters for events that would otherwise be silent: judge failures, classifier
fallbacks, blocked requests and stream errors. In 30 captured traces the local off-topic model was
the largest share of request time at 27.6% ([trace export](evidence/trace_summary.md)).

<img src="docs/assets/demo/phoenix_trace_request.jpg" alt="Phoenix trace of one request showing stage spans with latencies, tokens and cost, and empty input and output columns" width="720">

*A real request on the current code: stages, timings, tokens and cost, with no question or answer
text ([terminal output of the same run](reports/demo/run_demo.txt)).*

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

**Access.** With `API_KEYS` empty, the service answers only direct requests from the same machine.
Set `API_KEYS` before anyone else can reach it, and send `X-API-Key` with each request. Paid work
stops for the day at `DAILY_COST_LIMIT_USD` (default 1.00).

## Tests and validation

Tests need no key and spend nothing; SDK clients and model loading are mocked.

```bash
make test
```

```bash
make eval-offline
```

The documentation and evidence checks need only Python 3 (`make lint` also needs uv):

```bash
make lint check-links results guard-benchmark
```

[CI](.github/workflows/ci.yml) runs the same checks and fails if the published results drift from the
raw evidence. Mocked tests verify wiring and logic, not model behaviour.

## Live Fact-Checker Integration Verification

The running service was checked once, on 2026-12-08, in the Udacity workspace
([report](reports/integration/FACT_CHECKER_LIVE_VALIDATION.md)). The three kinds of evidence are kept
apart:

| Evidence | Executed | Passing | Failing |
|---|---|---|---|
| Real model | 9 requests | 8 | 1 |
| Injected answers (stand-in model, real application) | 15 scenarios, 19 requests | 19 requests | 0 |
| Offline tests (mocked models, in CI) | 15 scenarios in `tests/integration/` | 15 | 0 |

- **One real error was caught.** `gpt-4o` said no paddle weighs more than 8.35 oz (one weighs 8.4 oz).
  The answer was withheld, not cached, and the correct paddle was shown.
- **The failure:** the cache answered a comparison about power and control with the cached answer to
  an earlier comparison about weight and price. This is not fixed.
- **Limits:** one run, not a measure of accuracy. Streaming requests record no fact-check span, and
  the Phoenix UI was not inspected (spans were read through its API).

## Limitations

- Not hosted: there is no public demo and no video. A [demo script and runbook](demo/DEMO_RUNBOOK.md)
  and one run's captured output exist.
- The judge accepts about one unsupported test answer in three, rejects some correct ones, and its
  verdicts can vary between calls. The fact-checker only covers claims the records can settle.
- Interactive streaming (the default) delivers text before the groundedness verdict. Names and postal
  addresses in answers are not redacted.
- The query planner is rule-based English. Unfamiliar phrasing ("under eighty five bucks") goes to
  the model; it is not answered exactly.
- Completeness checks that requested values are present, not that the model's statements are right.
- The evaluation set was written by the author of the code, and one golden reference is incomplete.
- Single process: embedded Chroma, in-memory limits and counters and a file cost log do not scale out.
- The cache checks and injection regexes are heuristics. A cached answer can be served to a different
  question about the same products ([observed case](reports/integration/FACT_CHECKER_LIVE_VALIDATION.md)).
- `/query/stream` records no stage spans or trace id, and if the trace server is unreachable,
  requests become very slow.

## Production roadmap

1. Run the fact-checker in the live service on fresh questions, and have someone else label them.
2. Reference answers, and questions written by someone else.
3. Alerting on `/metrics`, and a considered fail-closed policy for the judge.
4. Shared vector store, cache, rate limits and cost ledger for more than one process.
5. Per-user identities and keys in place of static API keys.

## Documentation

[Fact-checker design](docs/FACT_CHECKER_DESIGN.md) · [Final report](docs/FINAL_EVALUATION_REPORT.md) · [Evaluation](docs/EVALUATION.md) · [Baseline](docs/BASELINE.md) · [Results](docs/RESULTS.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) ·
[Engineering review](docs/PORTFOLIO_REVIEW.md) · [Final hardening audit](docs/FINAL_HARDENING_AUDIT.md) ·
[Demo](demo/DEMO_RUNBOOK.md) · [Recording guide](demo/RECORDING_GUIDE.md) · [Judge investigation](docs/JUDGE_REGRESSION_INVESTIGATION.md) · [Attribution](docs/ATTRIBUTION.md) ·
[Licensing](docs/LICENSING.md) · [Course writeup](WRITEUP.md)

## Attribution

Built on Udacity's `cd15156-llm-ops-starter`, which provides the service, guard, cache, tracing,
cost, ingestion and streaming layers. See [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md) for the file-level
split and [LICENSE.txt](LICENSE.txt) for Udacity's terms.
