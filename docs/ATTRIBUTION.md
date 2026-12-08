# Attribution

This repository starts from Udacity's `cd15156-llm-ops-starter`, the starter for the course's
"Production LLM FAQ Service" project. Udacity's copyright notice is kept in
[LICENSE.txt](../LICENSE.txt), and the course brief in [INSTRUCTIONS.md](../INSTRUCTIONS.md) is
unmodified.

The split below comes from comparing files byte for byte with the starter archive. A file listed as
modified is still mostly starter code unless noted.

## Provided by the Udacity starter

The RAG pipeline and response schema; the 30 seed products; the two-tier router; regex and LLM Guard
input checks; the LLM output judge; Chroma semantic cache; Phoenix tracing; cost log, dashboard and
savings report; file-watcher ingestion; the streaming endpoint; the RAGAS runner and `top_k` sweep
script; the golden test set; and most of the unit tests.

133 files were unchanged at submission, 30 of them under `src/`.

## Added or changed for the course submission

Summarised in [STARTER_AUDIT.md](STARTER_AUDIT.md): end-to-end stage tracing, extra ingestion
validation and cache invalidation, classifier fallback and cost logging, a cache product guard,
five injection patterns and two PII types, evaluation statistics and regression floors, an optional
third routing tier, and 5 fictional products.

Starter files modified:

- `.env.example`
- `.gitignore`
- `Makefile`
- `prompts/classifier.j2`
- `scripts/cost_report.py`
- `scripts/eval_topk_sweep.py`
- `scripts/run_eval.py`
- `scripts/seed_cost_log.py`
- `scripts/seed_traces.py`
- `src/cache/__init__.py`
- `src/cache/semantic.py`
- `src/config.py`
- `src/cost/dashboard.py`
- `src/cost/tracker.py`
- `src/gateway/classifier.py`
- `src/gateway/router.py`
- `src/gateway/routes.py`
- `src/guardrails/input_guards.py`
- `src/ingestion/watcher.py`
- `src/optimization/routes.py`
- `src/optimization/streaming.py`
- `src/pricing.py`
- `src/rag/pipeline.py`
- `src/tracing/trace_export.py`
- `tests/integration/test_dependency_graph.py`

New code files:

- `migration/UDACITY_RUNBOOK.md`
- `migration/build_writeup.py`
- `migration/collect_evidence.py`
- `migration/package.py`
- `migration/preflight.py`
- `scripts/cache_experiment.py`
- `scripts/cost_projection.py`
- `scripts/eval_report.py`
- `scripts/ttft_experiment.py`
- `src/cache/guard.py`
- `src/evaluation/report.py`
- `src/spans.py`

New tests:

- `tests/capstone/__init__.py`
- `tests/capstone/_load.py`
- `tests/capstone/test_catalog.py`
- `tests/capstone/test_guardrail_additions.py`
- `tests/capstone/test_ingestion_and_cache.py`
- `tests/capstone/test_reporting.py`
- `tests/capstone/test_routing_and_cost.py`
- `tests/capstone/test_tracing_and_tooling.py`

## Evaluation experiments

Outputs of runs in the course workspace: [reports/](../reports) (RAGAS and `top_k` sweep) and
[evidence/](../evidence) (guardrail, routing, ingestion, cost, cache, latency and trace captures).
The analysis in [RESULTS.md](RESULTS.md) was written afterwards from those files.

## Portfolio engineering improvements

Added after submission; see [PORTFOLIO_REVIEW.md](PORTFOLIO_REVIEW.md).

New files:

- `.github/workflows/ci.yml`
- `data/golden_relevance.json`
- `scripts/analyze_evidence.py`
- `scripts/check_links.py`
- `scripts/guard_regex_benchmark.py`
- `src/guardrails/redaction.py`
- `src/metrics.py`
- `tests/security/__init__.py`
- `tests/security/test_input_and_prompt_safety.py`
- `tests/security/test_output_redaction.py`
- `tests/security/test_reliability.py`
- `tests/security/test_streaming_safety.py`

Modified files:

- `.env.example`
- `Makefile`
- `migration/preflight.py`
- `pyproject.toml`
- `scripts/harvest_evidence.py`
- `src/config.py`
- `src/gateway/classifier.py`
- `src/gateway/routes.py`
- `src/guardrails/llm_guard/input_guards.py`
- `src/guardrails/llm_guard/output_guards.py`
- `src/guardrails/llm_judge/output_guards.py`
- `src/optimization/routes.py`
- `src/rag/generator.py`
- `src/vectordb/embedder.py`
- `tests/integration/test_dependency_graph.py`

## Phase 3: structured retrieval, synchronisation and service controls

New files:

- `data/eval/v1/questions.jsonl`
- `docs/BASELINE.md`
- `docs/EVALUATION.md`
- `scripts/eval_harness.py`
- `scripts/sync_catalog.py`
- `src/catalog/` (all files)
- `src/gateway/controls.py`
- `src/ingestion/sync.py`
- `src/rag/completeness.py`
- `tests/catalog/` (all files)
- `tests/evaluation/test_harness.py`
- `tests/security/test_service_controls.py`

Starter files changed in this phase include `src/rag/retriever.py`, `src/ingestion/watcher.py`,
`src/cache/semantic.py`, `src/gateway/app.py`, `router.py` and `routes.py`,
`src/optimization/routes.py`, `scripts/load_data.py` and four existing tests whose expectations
changed with the behaviour.

## Final hardening

New files:

- `data/eval/v2/` and `data/security/injection_cases.jsonl`
- `demo/` (all files)
- `docs/FINAL_HARDENING_AUDIT.md`
- `scripts/build_eval_v2.py`, `injection_report.py`, `trace_policy_evidence.py`
- `src/guardrails/answer_checks.py`
- `src/safe_log.py`
- `src/tracing/otlp.py` and `safe_export.py`
- the tests listed in the audit

## Third-party models and data

Guard models are downloaded at run time and carry their own licences; `dslim/bert-base-NER` is used
for names in place of the non-commercial default. "ThirdShot Labs" products are fictional. Other
product names in the starter catalog belong to their owners.
