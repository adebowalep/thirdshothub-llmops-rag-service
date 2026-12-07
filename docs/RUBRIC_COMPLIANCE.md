# Rubric compliance matrix

Statuses refer to the submitted version. Evidence was not re-captured after later changes.

Statuses: **V** verified by the stated test or by a run in the course workspace.
**A** implemented, not exercised as written. Evidence is quoted in `WRITEUP.md`.

## Retrieval layer

| Requirement | Code / file | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| 5+ new products | `data/products/prod_031..035` | test_catalog | `make preflight` | the files | V | none |
| Schema compliance | `watcher.py::validate_product` | test_catalog | `make preflight` | the files | V | none |
| Vector ingestion | `scripts/load_data.py` | `tests/vectordb/` (mocked) | `make load-data` | terminal | V | none |
| Retrieval returns new product | `src/rag/` | none offline | `make evidence` | `evidence/sections/d1.md` | V | none |

## Generation and routing

| Requirement | Code / file | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| Structured `QueryResponse` | `src/models.py` | `tests/integration/test_schema_completeness.py` | `make evidence` | `sections/d2.md` | V | none |
| top_k 3/5/10 sweep, 4 metrics | `scripts/eval_topk_sweep.py` | test_reporting | `make eval-topk-sweep` | `reports/topk_results.md` | V | none |
| Recommended top_k + 2 deltas | `src/evaluation/report.py` | test_reporting | same | same + writeup conclusion | V | none |
| 3+ routed queries, models differ | `src/gateway/` | `tests/gateway/`, test_routing_and_cost | `make evidence` | `sections/d3.md` | V | none |
| Classification noted | cost log | test_routing_and_cost | same | same + rationale | V | none |

## Data, quality and safety

| Requirement | Code / file | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| 3 valid inbox ingests, queryable | `watcher.py` | test_ingestion_and_cache | `make evidence-ingest` | `sections/d4.md` | V | none |
| 1 malformed quarantined + `.error.txt` | `watcher.py` | `tests/ingestion/` | same | same | V | none |
| RAGAS aggregate, 4 metrics | `scripts/run_eval.py` | `tests/evaluation/` | `make eval` | `reports/eval_report.md` | V | none |
| Lowest metric + cause | `report.py` | test_reporting | `make eval-report` | same | V | none |
| Data-driven threshold + action | `report.py` | test_reporting | `make eval-report` | same | V | none |
| 3+ patterns or new PII type | `input_guards.py` | test_guardrail_additions | `make test` | code | V | none |
| `blocked_by` positive and negative per addition | route | test_guardrail_additions (regex layer) | `make evidence` | `sections/d6.md` | V | none |

## Observability and cost

| Requirement | Code / file | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| 10+ traced queries | `src/spans.py` | test_tracing_and_tooling | `make evidence` | `evidence/trace_ids.json` | V | none |
| Trace with retrieval, classification, generation | `trace_export.py` | test_tracing_and_tooling | `make show-traces` | `sections/d7.md` | V | none |
| Slowest step and its fraction | `trace_export.py` | test_tracing_and_tooling | same | same | V | none |
| 50+ cost entries, 5-line excerpt | `src/cost/tracker.py` | `tests/cost/` | `make evidence` | `sections/d8.md` | V | none |
| Dashboard screenshot | `dashboard.py` | `tests/cost/` | browser | `evidence/cost_dashboard.png` | V | none |
| Per-tier count and average | `cost_report.py` | `tests/cost/` | `make cost-report` | `sections/d8.md` | V | none |
| Savings vs. named baseline | `cost_report.py` | test_routing_and_cost | same | same | V | none |

## Submission quality

| Requirement | Code / file | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| WRITEUP with 9 ordered sections | `WRITEUP.md` | preflight | `make preflight` | file | V | none |
| 195+ tests passing | `tests/` | all | `make test` | `sections/d9.md` | V | none |
| `make verify` 0 failed | `scripts/verify_capstone.py` | n/a | `make verify` | `sections/d9.md` | V | none |
| No secrets committed | `.gitignore`, preflight | test_tracing_and_tooling | `make preflight` | output | V | none |
| Branch and commit SHA | runbook L | n/a | `git rev-parse` | submission notes | V | none |
| Reproducible instructions | runbook, README | preflight | n/a | files | A | follow once |

## Optional

| Feature | Code | Test | Command | Evidence | Status | Outstanding |
|---|---|---|---|---|---|---|
| Semantic cache | `src/cache/` | test_ingestion_and_cache | `make cache-experiment` | `evidence/cache_experiment.md` | V | none |
| Streaming TTFT | `src/optimization/` | `tests/optimization/` | `make ttft` | `evidence/ttft_results.md` | V | none |
| Third routing tier | classifier, router | test_routing_and_cost | runbook | writeup appendix | V | none |
| Cost at scale | `scripts/cost_projection.py` | test_routing_and_cost | `make cost-projection` | `evidence/cost_projection.md` | V | none |
