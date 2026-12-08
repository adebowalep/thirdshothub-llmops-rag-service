"""HTTP API: POST /query, GET /health.

The ``/query`` handler composes the full LLM Ops stack the course teaches:
input guards (regex-based prompt-injection detection + PII redaction),
semantic cache lookup against the redacted question, the tiered model
router, and output guards (hallucination + off-topic). Cleaned questions
are cached only after passing the output guards. Blocked or filtered
requests return a safe ``QueryResponse`` with ``blocked_by`` set.

Layer-by-layer alternates (``guarded_route_query``, ``cached_route_query``,
the LLM-Guard variant) remain available as standalone wrappers for tests
and for module-by-module exploration in the curriculum.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from src import metrics
from src.cache.semantic import lookup as cache_lookup
from src.cache.semantic import store as cache_store
from src.config import settings
from src.gateway.controls import require_access, require_budget
from src.gateway.router import catalog_response, route_query
from src.guardrails.answer_checks import public_reason, reject_reason
from src.guardrails.llm_guard.input_guards import detect_pii, detect_prompt_injection
from src.guardrails.llm_judge.output_guards import (
    check_hallucination,
    is_off_topic,
    last_check_unverified,
    reset_check_status,
)
from src.guardrails.redaction import redact_response, redact_text
from src.guardrails.wrapper import (
    SAFE_BLOCKED_MESSAGE,
    SAFE_FILTERED_MESSAGE,
    _safe_response,
)
from src.models import QueryResponse
from src.rag.completeness import missing_details
from src.rag.generator import prompt_version
from src.spans import ROOT_SPAN, current_trace_id, span
from src.verification import catalog_corrections, check_catalog_claims

router = APIRouter()


class QueryRequest(BaseModel):
    """Customer-facing FAQ request body.

    ``question`` is capped at 4000 characters as a cheap LLM04 (model DoS)
    mitigation: real FAQ questions never approach this size, and Pydantic
    rejects the request with HTTP 422 before any LLM or embedding call.
    ``top_k`` is bounded so a single request can't pull a runaway number
    of chunks out of Chroma.
    """

    question: str = Field(..., min_length=1, max_length=4000)
    top_k: int = Field(5, ge=1, le=20)


def _annotate_pii(
    response: QueryResponse, pii_found: list[str], output_pii: list[str] = []
) -> QueryResponse:
    """Tag a non-blocked response with which PII categories were redacted.

    Only ``blocked_by`` changes: ``pii_redacted`` refers to the question and
    ``output_pii_redacted`` to the answer or source text.
    """
    notes = []
    if pii_found:
        notes.append(f"pii_redacted: {','.join(pii_found)}")
    if output_pii:
        metrics.increment("output_pii_redactions")
        notes.append(f"output_pii_redacted: {','.join(output_pii)}")
    if not notes:
        return response
    return response.model_copy(update={"blocked_by": "; ".join(notes)})


def _complete(question: str, response: QueryResponse) -> QueryResponse:
    """Append requested catalog attributes the model left out."""
    if not settings.completeness_check:
        return response
    extra = missing_details(question, response.answer)
    if not extra:
        return response
    metrics.increment("answers_completed")
    return response.model_copy(update={"answer": response.answer + extra})


def _traced(response: QueryResponse) -> QueryResponse:
    """Stamp blocked and cached responses with *this* request's trace id.

    A cache hit would otherwise return the id of the trace that first
    produced the answer. Left unchanged when tracing is off.
    """
    trace_id = current_trace_id()
    if trace_id is None:
        return response
    return response.model_copy(update={"trace_id": trace_id})


def _record_block(root, reason: str) -> None:
    """The category only: the rest of a reason may describe request content."""
    root.set_attribute("guard.decision", "blocked")
    root.set_attribute("guard.category", reason.split(":", 1)[0])


@router.post("/query", response_model=QueryResponse, dependencies=[Depends(require_access)])
def query(request: QueryRequest) -> QueryResponse:
    """Run the full guarded + cached + traced FAQ pipeline.

    The handler intentionally inlines the layer composition rather than
    delegating to a single wrapper, because seeing the order of layers at
    the HTTP boundary is part of the lesson:

    1. ``detect_prompt_injection`` — short-circuits to a safe response on
       match. The LLM is never called for blocked input.
    2. ``detect_pii`` — redacts emails, phone numbers, SSNs, credit cards.
       The redacted text is what flows downstream; raw PII never reaches
       the cache, the LLM, or the tracing backend.
    3. ``catalog_response`` — list, filter, superlative and numeric comparison
       questions are answered from the catalog with no model call.
    4. ``cache_lookup`` — returns a cached ``QueryResponse`` if the
       embedding is within the similarity threshold of a prior query.
    5. ``route_query`` — classify simple/complex, dispatch to the right
       model, run the traced RAG pipeline, log per-request cost.
    6. Output guards. The catalog fact-checker withholds answers whose
       claims the product records disprove; ``check_hallucination`` (the LLM
       judge) covers everything the checker cannot fully verify; and
       ``is_off_topic`` runs last. A flagged response is **not** cached.
    7. Completeness — requested attributes of named products that the model
       omitted are appended from the catalog.
    8. ``redact_response`` — structural PII is removed from the answer and
       source text before they are cached or returned.
    9. ``cache_store`` — persist the (cleaned-question, response) pair
       only after the output guards actually returned a verdict.

    Standalone wrappers (``guarded_route_query`` in ``src.guardrails`` and
    ``cached_route_query`` in ``src.cache``) compose the same pieces in
    isolation; they remain for tests and module-by-module exploration.

    Declared with ``def`` so FastAPI runs it in a worker thread: every stage
    makes blocking calls, which in an ``async def`` handler would stall all
    other requests, including ``/health``.
    """
    metrics.increment("query_requests")
    # One root span per request so guard, cache, classification, retrieval,
    # generation and output-check stages land in the same trace. The raw
    # question is never attached: only the PII-redacted text is.
    with span(ROOT_SPAN) as root:
        with span("input_guard.injection"):
            reason = detect_prompt_injection(request.question)
        if reason:
            metrics.increment("input_blocked")
            _record_block(root, reason)
            return _traced(_safe_response(SAFE_BLOCKED_MESSAGE, blocked_by=reason))
        with span("input_guard.pii"):
            cleaned, pii_found = detect_pii(request.question)
        # Exported only with TRACE_CONTENT=true (src/tracing/safe_export.py).
        root.set_attribute("input.value", cleaned)
        root.set_attribute("rag.prompt_version", prompt_version())

        with span("catalog.answer") as current:
            exact = catalog_response(cleaned)
            current.set_attribute("catalog.answered", exact is not None)
        if exact:
            safe, output_pii = redact_response(exact)
            return _annotate_pii(_traced(safe), pii_found, output_pii)

        require_budget()  # everything below calls a paid API
        with span("cache.lookup") as current:
            cached = cache_lookup(cleaned)
            current.set_attribute("cache.hit", cached is not None)
        if cached:
            metrics.increment("cache_hits")
            safe, output_pii = redact_response(cached)
            return _annotate_pii(_traced(safe), pii_found, output_pii)

        response = route_query(cleaned, top_k=request.top_k)

        reset_check_status()
        reason = reject_reason(response.answer)
        report = None
        if not reason:
            with span("output_guard.fact_check") as current:
                if report := check_catalog_claims(response.answer):
                    current.set_attribute("guard.decision", report.decision)
                    reason = report.block_reason
        # The judge is skipped only when every word was checked against records.
        if not reason and not (report and report.decision == "verified"):
            with span("output_guard.hallucination"):
                reason = check_hallucination(response.answer, response.sources)
        if not reason:
            with span("output_guard.off_topic"):
                reason = is_off_topic(response.answer)
        if reason:
            metrics.increment("output_blocked")
            metrics.increment(f"output_blocked:{reason.split(':', 1)[0]}")
            _record_block(root, reason)
            # Catalog text is output too: it passes the same redaction.
            corrections, _ = redact_text(catalog_corrections(report, cleaned))
            message = SAFE_FILTERED_MESSAGE + corrections
            return _traced(_safe_response(message, blocked_by=public_reason(reason)))

        verified = not last_check_unverified()
        response, output_pii = redact_response(_complete(cleaned, response))
        root.set_attribute("guard.decision", "passed" if verified else "unverified")
        root.set_attribute("output.value", response.answer)
        # An answer nobody checked is served (fail-open) but never replayed.
        if verified:
            with span("cache.store"):
                cache_store(cleaned, response)
        return _annotate_pii(response, pii_found, output_pii)


@router.get("/health")
async def health() -> dict:
    """Liveness probe. Returns 200 with no dependency checks.

    Intentionally cheap so a load balancer can hit it frequently. Does
    *not* verify Chroma or OpenAI connectivity — those are observed via
    the cost log and Phoenix traces, not at this seam.
    """
    return {"status": "ok"}


@router.get("/metrics", dependencies=[Depends(require_access)])
def service_metrics() -> dict:
    """Process-local counters (no request content)."""
    return {"counters": metrics.snapshot()}
