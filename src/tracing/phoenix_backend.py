"""Phoenix-backed RAG tracing.

Embedded mode (the default): ``phoenix.launch_app()`` starts an
in-process Phoenix UI at ``http://{host}:{port}`` — no Docker, no
signup. Spans are exported to it through an allowlisting exporter
(``safe_export``), and ``OpenAIInstrumentor`` traces every OpenAI SDK call
with content capture turned off.

The decorator emits a root ``rag_query`` span carrying RAG metadata
(latency, confidence, cost, top_k, model) plus a child ``rag_generation``
span carrying token counts. Neither carries question or answer text. The trace_id (32-char
hex) is injected back into the returned ``QueryResponse``.

When tracing is uninitialised (e.g. during tests, before ``init_tracing``
runs), OpenTelemetry returns a no-op tracer; the decorator still runs,
spans are dropped silently, and ``trace_id`` is ``None``.
"""

import functools
import os
import time
from typing import Callable

from opentelemetry import trace as otel_trace
from opentelemetry.trace import Status, StatusCode

from src.config import settings
from src.models import QueryResponse
from src.rag import run_pipeline

_tracer_provider = None
_phoenix_session = None

_HIDDEN_CONTENT = (
    "INPUTS", "OUTPUTS", "INPUT_MESSAGES", "OUTPUT_MESSAGES", "INPUT_TEXT",
    "OUTPUT_TEXT", "PROMPTS", "CHOICES", "EMBEDDINGS_TEXT", "EMBEDDINGS_VECTORS",
    "EMBEDDING_VECTORS", "LLM_INVOCATION_PARAMETERS", "RETRIEVAL_DOCUMENTS",
)


def init_tracing() -> None:
    """Launch embedded Phoenix (if configured) and register the tracer.

    Idempotent — safe to call from multiple lifespan startups.
    """
    global _tracer_provider, _phoenix_session

    if settings.phoenix_embedded and _phoenix_session is None:
        import phoenix as px

        # Phoenix deprecated `launch_app(host=, port=)` kwargs in favour of
        # PHOENIX_HOST / PHOENIX_PORT env vars; setdefault preserves any
        # explicit override (e.g. PHOENIX_HOST_ROOT_PATH set by make
        # serve-proxy alongside these in the Udacity Workspace flow).
        os.environ.setdefault("PHOENIX_WORKING_DIR", settings.phoenix_working_dir)
        os.environ.setdefault("PHOENIX_HOST", settings.phoenix_host)
        os.environ.setdefault("PHOENIX_PORT", str(settings.phoenix_port))
        _phoenix_session = px.launch_app()

    if _tracer_provider is None:
        from openinference.instrumentation.openai import OpenAIInstrumentor

        from src.tracing import otlp

        # The instrumentation records prompts and raw model output by default,
        # before any redaction. Turn that off at the source; the exporter
        # allowlist (src/tracing/safe_export.py) enforces it again.
        for name in _HIDDEN_CONTENT:
            os.environ[f"OPENINFERENCE_HIDE_{name}"] = "true"
        endpoint = (
            f"http://{settings.phoenix_host}:{settings.phoenix_port}/v1/traces"
        )
        _tracer_provider = otlp.install(
            endpoint, settings.phoenix_project_name, settings.trace_content
        )
        OpenAIInstrumentor().instrument(tracer_provider=_tracer_provider)


def flush() -> None:
    """Force-flush queued spans on shutdown."""
    if _tracer_provider is not None:
        try:
            _tracer_provider.force_flush()
        except Exception:
            # Shutdown path — never let a flush failure crash the server
            pass


def _set_str_attr(span, key: str, value) -> None:
    """OTel attributes must be primitives; coerce non-primitives to str."""
    if isinstance(value, (str, int, float, bool)):
        span.set_attribute(key, value)
    else:
        span.set_attribute(key, str(value))


def trace_rag_query(
    fn: Callable[..., QueryResponse],
) -> Callable[..., QueryResponse]:
    """Wrap a function returning ``QueryResponse`` with a Phoenix root span."""

    @functools.wraps(fn)
    def wrapper(question: str, *args, **kwargs) -> QueryResponse:
        tracer = otel_trace.get_tracer("src.tracing.phoenix_backend")
        # No question, answer or source text is set here: this runs before the
        # output checks and redaction.
        with tracer.start_as_current_span(
            "rag_query", record_exception=False, set_status_on_exception=False
        ) as span:
            for k, v in kwargs.items():
                _set_str_attr(span, f"rag.input.{k}", v)

            start = time.perf_counter()
            try:
                response = fn(question, *args, **kwargs)
            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR))
                span.set_attribute("error.type", type(exc).__name__)
                raise

            latency_ms = (time.perf_counter() - start) * 1000

            with tracer.start_as_current_span("rag_generation") as gen:
                gen.set_attribute("llm.model_name", response.model)
                gen.set_attribute(
                    "llm.token_count.prompt", response.tokens.prompt_tokens
                )
                gen.set_attribute(
                    "llm.token_count.completion",
                    response.tokens.completion_tokens,
                )
                gen.set_attribute(
                    "llm.token_count.total", response.tokens.total
                )
                gen.set_attribute("rag.cost_usd", response.cost_usd)

            span.set_attribute("rag.latency_ms", latency_ms)
            span.set_attribute("rag.confidence", response.confidence)
            span.set_attribute("rag.cost_usd", response.cost_usd)
            span.set_attribute("rag.top_k", len(response.sources))
            span.set_attribute("rag.model", response.model)

            ctx = span.get_span_context()
            trace_id = (
                format(ctx.trace_id, "032x") if ctx and ctx.is_valid else None
            )
            return response.model_copy(update={"trace_id": trace_id})

    return wrapper


@trace_rag_query
def traced_pipeline(
    question: str, model: str | None = None, top_k: int = 5
) -> QueryResponse:
    """``rag.run_pipeline`` with Phoenix instrumentation."""
    return run_pipeline(question, model=model, top_k=top_k)
