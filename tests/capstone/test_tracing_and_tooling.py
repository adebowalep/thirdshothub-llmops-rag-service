"""Trace stage analysis, request spans, and the migration tooling."""

import json
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
from fastapi.testclient import TestClient

from src.gateway.app import create_app
from src.models import QueryResponse, Source, TokenUsage
from src.spans import STAGE_SPANS, current_trace_id
from src.tracing.trace_export import render_markdown, summarize_traces

from tests.capstone._load import load

build_writeup = load("migration/build_writeup.py")
collector = load("migration/collect_evidence.py")
package = load("migration/package.py")
preflight = load("migration/preflight.py")

T0 = pd.Timestamp("2026-01-01T00:00:00Z")


def _span(trace, name, start, end, parent="p"):
    return {
        "context.trace_id": trace, "name": name, "parent_id": parent,
        "start_time": T0 + pd.Timedelta(milliseconds=start),
        "end_time": T0 + pd.Timedelta(milliseconds=end),
        "attributes.input.value": "q", "attributes.rag": {"model": "gpt-4o"} if name == "rag_query" else None,
        "attributes.llm.token_count.prompt": None, "attributes.llm.token_count.completion": None,
    }


def _trace_frame():
    return pd.DataFrame([
        _span("a" * 32, "query_request", 0, 1000, None),
        _span("a" * 32, "classification", 0, 200),
        _span("a" * 32, "rag_query", 200, 900),
        _span("a" * 32, "retrieval", 200, 300),
        _span("a" * 32, "generation", 300, 900),
        _span("a" * 32, "ChatCompletion", 310, 890),
        _span("b" * 32, "CreateEmbeddingResponse", 0, 50, None),  # script noise
    ])


def test_bottleneck_is_a_stage_with_share_of_whole_request():
    (summary,) = summarize_traces(_trace_frame(), last_n=5)
    assert summary["latency_ms"] == 1000.0
    assert summary["slowest_span"] == "generation"
    assert {s["stage"]: s["pct"] for s in summary["stages"]} == {
        "classification": 20.0, "retrieval": 10.0, "generation": 60.0
    }
    report = render_markdown([summary], 1)
    assert "**Slowest step:** `generation` at 600.0 ms, 60.0% of total request latency." in report


def test_request_emits_every_stage_span_and_never_the_raw_pii():
    names, attributes = [], {}

    @contextmanager
    def fake_span(name, **_):
        names.append(name)
        handle = MagicMock()
        handle.set_attribute.side_effect = lambda k, v: attributes.__setitem__(k, v)
        yield handle

    response = QueryResponse(
        answer="a paddle", sources=[Source(doc_id="p", chunk_text="x", similarity_score=0.9)],
        confidence=0.9, model="gpt-4o-mini",
        tokens=TokenUsage(prompt_tokens=1, completion_tokens=1), cost_usd=0.0,
    )
    with patch("src.gateway.routes.span", fake_span), \
         patch("src.gateway.routes.cache_lookup", return_value=None), \
         patch("src.gateway.routes.cache_store"), \
         patch("src.gateway.routes.route_query", return_value=response), \
         patch("src.gateway.routes.check_hallucination", return_value=None), \
         patch("src.gateway.routes.is_off_topic", return_value=None):
        TestClient(create_app()).post("/query", json={"question": "mail me at a@b.com"})

    assert names == [
        "query_request", "input_guard.injection", "input_guard.pii", "catalog.answer",
        "cache.lookup",
        "output_guard.fact_check", "output_guard.hallucination", "output_guard.off_topic",
        "cache.store",
    ]
    assert set(names[1:]) <= set(STAGE_SPANS)
    assert "a@b.com" not in attributes["input.value"]


def test_trace_id_is_none_when_not_tracing():
    assert current_trace_id() is None


def test_writeup_fill_is_idempotent_and_marks_missing_evidence(tmp_path):
    (tmp_path / "evidence/sections").mkdir(parents=True)
    (tmp_path / "evidence/sections/d1.md").write_text("real \\d output")
    text = "analysis\n<!-- EVIDENCE:d1 -->\nold\n<!-- /EVIDENCE:d1 -->\n<!-- EVIDENCE:eval -->\n\n<!-- /EVIDENCE:eval -->\n"
    once, pending = build_writeup.fill(text, tmp_path)
    twice, _ = build_writeup.fill(once, tmp_path)
    assert once == twice and "real \\d output" in once and once.startswith("analysis")
    assert pending == ["eval"] and "PENDING UDACITY EXECUTION" in once


def test_collector_redacts_keys():
    fake = "voc-" + "1" * 30
    assert fake not in collector.scrub(f"key={fake}")


def test_collector_needs_a_server_for_live_steps():
    assert collector.main(["--url", "http://127.0.0.1:1", "--only", "routing"]) == 2


def test_package_excludes_secrets_and_local_state():
    for relative in (".env", ".venv/x.py", "data/chroma/a.bin", "data/inbox/x.json",
                     "data/cost_log.jsonl", "src/__pycache__/a.pyc", "data/phoenix/db.sqlite"):
        assert not package.included(Path(relative)), relative
    for relative in (".env.example", "uv.lock", "data/inbox/.gitkeep", "data/inbox-demo/a.json",
                     "src/cache/guard.py", "evidence/sections/d1.md"):
        assert package.included(Path(relative)), relative


def test_package_build_has_single_top_folder(tmp_path):
    target = tmp_path / "p.zip"
    package.build(target)
    names = zipfile.ZipFile(target).namelist()
    assert all(n.startswith("ThirdShotHub-LLMOps-Capstone/") for n in names)
    assert "ThirdShotHub-LLMOps-Capstone/Makefile" in names


def test_preflight_secret_pattern_ignores_placeholder():
    assert not preflight.SECRET.search("OPENAI_API_KEY=sk-your-openai-api-key")
    assert preflight.SECRET.search("voc-" + "9" * 24)


def test_preflight_product_checks_pass():
    preflight.results.clear()
    preflight.check_products()
    assert [status for status, _ in preflight.results] == ["PASS", "PASS"]


def test_watcher_import_does_not_pull_in_the_web_app():
    """`make watch` imports only ingestion; it must not cycle through the app."""
    import ast

    tree = ast.parse((Path(__file__).resolve().parents[2] / "src/cache/__init__.py").read_text())
    eager = [n.module for n in tree.body if isinstance(n, ast.ImportFrom)]
    assert eager == ["src.cache.semantic"]
