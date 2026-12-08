"""Named pipeline-stage spans on top of the OpenTelemetry API.

Shared infrastructure (like ``pricing``): any package may import it. When
no tracer provider is registered (tests, ``TRACING_BACKEND=none``) the
OpenTelemetry API hands out non-recording spans, so every call here is a
cheap no-op and ``current_trace_id()`` returns ``None``.
"""

from contextlib import contextmanager

from opentelemetry import trace as otel_trace

ROOT_SPAN = "query_request"

# Stages the trace report compares against total request latency. Wrapper
# spans (the root and ``rag_query``) are excluded because they contain
# the stages and would always "win".
STAGE_SPANS = (
    "input_guard.injection",
    "input_guard.pii",
    "catalog.answer",
    "cache.lookup",
    "classification",
    "retrieval",
    "generation",
    "cost_logging",
    "output_guard.fact_check",
    "output_guard.hallucination",
    "output_guard.off_topic",
    "cache.store",
)


@contextmanager
def span(name: str, **attributes):
    """Open a child span named ``name``; ``None`` attributes are skipped."""
    tracer = otel_trace.get_tracer("src.spans")
    with tracer.start_as_current_span(name) as current:
        for key, value in attributes.items():
            if value is not None:
                current.set_attribute(key, value)
        yield current


def current_trace_id() -> str | None:
    """32-char hex id of the active trace, or ``None`` when not tracing."""
    ctx = otel_trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None
