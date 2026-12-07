# Starter audit

Audit of the supplied `starter/` before changes. Baseline: 228 tests passed on
the untouched code (Python 3.12, heavy libraries stubbed, one spaCy test file
excluded).

## Already working

RAG pipeline and `QueryResponse` contract; 30 seed products; two-tier router;
in-process inbox watcher with quarantine; RAGAS evaluation and top_k sweep
script; regex + LLM Guard input guards; LLM-judge output guard; Phoenix tracing
and markdown export; JSONL cost log, dashboard and savings report; Chroma
semantic cache; streaming endpoint; large pytest suite.

## Gaps and defects found

| Area | Finding | Resolution |
|---|---|---|
| Tracing | Classification ran outside the trace; no real retrieval/generation spans | Fixed |
| Ingestion | String/negative price or non-UTF-8 file not quarantined | Fixed |
| Ingestion + cache | Cached answers survived product updates | Fixed (clear on ingest) |
| Classifier | JSON array/string reply raised `AttributeError` | Fixed |
| Cost | Classifier call not logged; seeded rows indistinguishable from real | Fixed |
| Cache | Similar wording about another product could hit | Guard added (heuristic) |
| Streaming | TTFT comparison excluded retrieval on one side only | Fixed |
| Streaming | Cost was $0 for any model other than two hard-coded names | Fixed |
| Evaluation | Only means kept; missing values silently skipped | Fixed |
| Imports | `import src.optimization.routes` first raises a circular import | Pre-existing, not changed; the app imports it fine |
| Docs | `INSTRUCTIONS.md` says 25 seed products (there are 30) and links a `rubric.md` that is not in the archive | Noted |

## Missing rubric work

Five new products; new guardrail patterns; all live evidence; `WRITEUP.md`.

## Large downloads (avoided locally)

`llm-guard` pulls PyTorch and transformers; `make install-guardrails-models`
adds several hundred MB of models; `chromadb` pulls onnxruntime.

## Offline vs. needs the Vocareum API

Offline: all unit and integration tests (SDKs mocked), preflight, packaging,
report logic. Needs the API: `load-data`, `serve` + `/query`, ingestion,
`eval`, `eval-topk-sweep`, traces, real cost entries, cache and TTFT experiments.

## Risk of breaking behaviour

`summarize()` has an exact-shape test (kept); `src/cache` export is now lazy;
`summarize_traces` still handles the old `rag_query`-rooted shape.
