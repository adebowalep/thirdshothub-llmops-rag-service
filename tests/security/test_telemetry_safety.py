"""Synthetic sensitive values must not leave through traces, logs or errors.

Spans are produced and exported with the real OpenTelemetry SDK; only the
network exporter is replaced, by an in-memory one.
"""

import json
import logging
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode

from src.gateway.app import create_app
from src.guardrails.llm_judge import output_guards as judge
from src.models import QueryResponse, Source, TokenUsage
from src.safe_log import log_failure
from src.tracing.safe_export import SafeSpanExporter, build_tracer_provider

# Fabricated values in realistic shapes.
EMAIL = "marta.quill@example.org"
PHONE = "415-555-0142"
KEY = "voc" + "-" + "0" * 12 + "TESTONLY"  # assembled, so secret scanners stay strict
SENSITIVE = (EMAIL, PHONE, KEY)
SOURCE = Source(doc_id="p1", chunk_text=f"Ask {EMAIL}.", similarity_score=0.9)


def _exported_text(exporter) -> str:
    return "".join(span.to_json() for span in exporter.get_finished_spans())


def _provider(capture_content=False):
    exporter = InMemorySpanExporter()
    return build_tracer_provider(exporter, "test", capture_content), exporter


def _leaky_spans(tracer):
    """What a third-party instrumentation or a careless caller might record."""
    with tracer.start_as_current_span("ChatCompletion") as span:
        for key in (
            "input.value", "output.value", "llm.input_messages.0.message.content",
            "llm.output_messages.0.message.content", "llm.invocation_parameters",
            "embedding.embeddings.0.embedding.text", "rag.sources",
            "retrieval.documents.0.document.content", "tool.output", "http.request.header.authorization",
        ):
            span.set_attribute(key, " ".join(SENSITIVE))
        span.set_attribute("llm.token_count.total", 7)
        span.add_event("prompt", {"content": EMAIL})
        span.record_exception(RuntimeError(f"bad request for {EMAIL} with {KEY}"))
        span.set_status(Status(StatusCode.ERROR, f"failed on {PHONE}"))


def test_exporter_drops_content_events_and_messages_from_any_span():
    provider, exporter = _provider()
    _leaky_spans(provider.get_tracer("third.party"))
    (span,) = exporter.get_finished_spans()
    assert not [v for v in SENSITIVE if v in _exported_text(exporter)]
    assert dict(span.attributes) == {"llm.token_count.total": 7}
    assert [(e.name, dict(e.attributes)) for e in span.events] == [
        ("exception", {"exception.type": "RuntimeError"})
    ]
    assert span.status.status_code == StatusCode.ERROR and span.status.description is None


def test_content_opt_in_applies_to_the_request_span_only():
    provider, exporter = _provider(capture_content=True)
    tracer = provider.get_tracer("t")
    with tracer.start_as_current_span("query_request") as root:
        root.set_attribute("input.value", "redacted question")
        with tracer.start_as_current_span("rag_generation") as child:
            child.set_attribute("output.value", f"raw answer {EMAIL}")
    assert EMAIL not in _exported_text(exporter)
    assert "redacted question" in _exported_text(exporter)


def test_exporter_exports_nothing_if_filtering_fails():
    inner = MagicMock()
    with patch("src.tracing.safe_export.sanitize", side_effect=ValueError):
        SafeSpanExporter(inner).export([object()])
    inner.export.assert_not_called()


@pytest.mark.parametrize("capture_content", [False, True])
def test_whole_request_leaves_no_raw_values_in_traces_responses_or_cache(capture_content):
    provider, exporter = _provider(capture_content)
    answer = f"Write to {EMAIL} or call {PHONE}."
    response = QueryResponse(
        answer=answer, sources=[SOURCE], confidence=0.9, model="gpt-4o-mini",
        tokens=TokenUsage(prompt_tokens=1, completion_tokens=1), cost_usd=0.0,
    )
    with patch("opentelemetry.trace.get_tracer", provider.get_tracer), \
         patch("src.gateway.routes.cache_lookup", return_value=None), \
         patch("src.gateway.routes.cache_store") as store, \
         patch("src.gateway.routes.route_query", return_value=response), \
         patch("src.gateway.routes.check_hallucination", return_value=None), \
         patch("src.gateway.routes.is_off_topic", return_value=None):
        body = TestClient(create_app()).post(
            "/query", json={"question": f"I am {EMAIL}, phone {PHONE}. Who helps?"}
        ).json()
    assert exporter.get_finished_spans()
    for text in (_exported_text(exporter), json.dumps(body), store.call_args.args[1].model_dump_json(),
                 store.call_args.args[0]):
        assert EMAIL not in text and PHONE not in text


def test_failure_logs_carry_the_type_not_the_message(caplog):
    try:
        raise RuntimeError(f"upstream echoed {EMAIL} {KEY}")
    except RuntimeError as exc:
        log_failure(logging.getLogger("t"), logging.ERROR, "Call failed", exc)
    assert "RuntimeError" in caplog.text
    assert EMAIL not in caplog.text and KEY not in caplog.text


def test_unexpected_error_is_generic_to_the_client_and_the_log(caplog):
    with patch("src.gateway.routes.detect_prompt_injection", side_effect=RuntimeError(EMAIL)):
        client = TestClient(create_app())  # raises here if the error escapes the app
        response = client.post("/query", json={"question": "hello"})
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    assert EMAIL not in response.text and EMAIL not in caplog.text


@pytest.mark.parametrize("reply", [
    MagicMock(side_effect=RuntimeError(f"rejected: {EMAIL}")),
    MagicMock(return_value=MagicMock(choices=[MagicMock(message=MagicMock(content=f"not json {EMAIL}"))])),
])
def test_judge_failures_do_not_log_the_answer(caplog, reply):
    with patch.object(judge._client.chat.completions, "create", reply):
        judge.check_hallucination(f"Contact {EMAIL}", [SOURCE])
    assert caplog.records and EMAIL not in caplog.text
