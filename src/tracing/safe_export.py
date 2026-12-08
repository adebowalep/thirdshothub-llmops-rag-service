"""The telemetry policy, enforced where spans leave the process.

Every span passes through ``SafeSpanExporter``, including spans written by
third-party instrumentation, so a library that records content cannot export it.
Anything not listed here is dropped:

- attributes outside ``ALLOWED_ATTRIBUTES``;
- exception messages and stack traces (the exception type is kept);
- status descriptions, links and every other event.

``input.value`` and ``output.value`` are kept only when ``TRACE_CONTENT=true``
and only on the request span, where the route writes redacted text.
"""

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status

from src.spans import ROOT_SPAN

ALLOWED_ATTRIBUTES = frozenset({
    "openinference.span.kind",
    "llm.model_name", "llm.provider", "llm.system", "embedding.model_name",
    "llm.token_count.prompt", "llm.token_count.completion", "llm.token_count.total",
    "rag.latency_ms", "rag.confidence", "rag.cost_usd", "rag.top_k", "rag.model",
    "rag.input.top_k", "rag.input.model", "rag.prompt_version",
    "routing.classification", "routing.model",
    "retrieval.doc_ids", "catalog.answered", "cache.hit",
    "guard.decision", "guard.category",
    "error.type", "http.status_code",
})
CONTENT_ATTRIBUTES = frozenset({"input.value", "output.value"})


def safe_attributes(span_name: str, attributes, capture_content: bool = False) -> dict:
    allowed = set(ALLOWED_ATTRIBUTES)
    if capture_content and span_name == ROOT_SPAN:
        allowed |= CONTENT_ATTRIBUTES
    return {key: value for key, value in (attributes or {}).items() if key in allowed}


def sanitize(span: ReadableSpan, capture_content: bool = False) -> ReadableSpan:
    events = [
        Event(
            "exception",
            {"exception.type": str((event.attributes or {}).get("exception.type", "unknown"))},
            event.timestamp,
        )
        for event in span.events
        if event.name == "exception"
    ]
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=safe_attributes(span.name, span.attributes, capture_content),
        events=events,
        links=(),
        kind=span.kind,
        status=Status(span.status.status_code),
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


class SafeSpanExporter(SpanExporter):
    def __init__(self, inner: SpanExporter, capture_content: bool = False):
        self._inner = inner
        self._capture_content = capture_content

    def export(self, spans) -> SpanExportResult:
        try:
            cleaned = [sanitize(span, self._capture_content) for span in spans]
        except Exception:  # drop the batch rather than export it unfiltered
            return SpanExportResult.FAILURE
        return self._inner.export(cleaned)

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._inner.force_flush(timeout_millis)


def build_tracer_provider(
    exporter: SpanExporter, project: str, capture_content: bool = False
) -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"openinference.project.name": project}))
    provider.add_span_processor(SimpleSpanProcessor(SafeSpanExporter(exporter, capture_content)))
    return provider
