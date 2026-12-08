"""Streaming HTTP route — POST /query/stream as Server-Sent Events.

Lives in the optimization package, not the gateway, to keep the
forward-dependency rule: the gateway module is taught before
optimization, so the gateway code shouldn't depend on optimization.
``src.gateway.app`` mounts this router via ``include_router`` the same
way it mounts the cost dashboard — that's the documented exception.

Input guards run before the stream is opened: prompt-injection blocks
return a single ``data:`` event with ``blocked_by`` set, and PII in the
question is redacted before retrieval and generation. Structural PII is
redacted from tokens as they are released.

By default the hallucination judge runs once the stream completes and is
advisory only: it sets ``blocked_by`` on the final event but cannot retract
tokens already sent. With ``STREAM_BUFFER_UNTIL_CHECKED=true`` (strict mode,
recommended where a wrong or sensitive answer matters) nothing is sent until
the same output checks as ``/query`` pass, and an unavailable judge withholds
the answer. Strict mode gives up the time-to-first-token benefit. Neither mode
reads or writes the semantic cache.
"""

import json
import logging
from typing import Iterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src import metrics
from src.config import settings
from src.cost.tracker import log_request
from src.gateway.controls import require_access, require_budget
from src.gateway.classifier import classify
from src.gateway.router import catalog_response, select_model
from src.guardrails.answer_checks import public_reason, reject_reason
from src.guardrails.llm_guard.input_guards import detect_pii, detect_prompt_injection
from src.guardrails.llm_judge.output_guards import (
    check_hallucination,
    is_off_topic,
    last_check_unverified,
    reset_check_status,
)
from src.guardrails.redaction import StreamRedactor, redact_response, redact_text
from src.guardrails.wrapper import (
    SAFE_BLOCKED_MESSAGE,
    SAFE_FILTERED_MESSAGE,
    _safe_response,
)
from src.models import QueryResponse, TokenUsage
from src.optimization.streaming import stream_completion
from src.pricing import MODEL_PRICING, compute_cost
from src.rag.completeness import missing_details
from src.rag.generator import render_system_prompt
from src.rag.retriever import confidence_of, retrieve
from src.safe_log import log_failure
from src.verification import catalog_corrections, check_catalog_claims

router = APIRouter()
LOGGER = logging.getLogger(__name__)

STREAM_ERROR_MESSAGE = "The answer could not be generated. Please try again."


class StreamQueryRequest(BaseModel):
    """Request body for ``POST /query/stream``.

    Same shape and same caps as ``QueryRequest`` in the gateway's blocking
    route. Kept as a separate class so the streaming endpoint can evolve
    its own validation (e.g. a future ``stream_options`` field) without
    touching the blocking route.
    """

    question: str = Field(..., min_length=1, max_length=4000)
    top_k: int = Field(5, ge=1, le=20)


def _sse_event(payload: dict) -> str:
    """Serialize a dict as a Server-Sent Event ``data:`` frame."""
    return f"data: {json.dumps(payload)}\n\n"


def _blocked_stream(blocked: QueryResponse) -> Iterator[str]:
    """Yield exactly one ``done`` event for an injection-blocked request.

    Streaming-route equivalent of the blocking route's ``_safe_response``
    short-circuit: no tokens, no LLM call, just the safe ``QueryResponse``
    with ``blocked_by`` set so the client can render the refusal.
    """
    yield _sse_event({"type": "done", "response": json.loads(blocked.model_dump_json())})


def _notes(flag: str | None, pii_found: list[str], output_pii: list[str]) -> str | None:
    notes = [flag] if flag else []
    if pii_found:
        notes.append(f"pii_redacted: {','.join(pii_found)}")
    if output_pii:
        metrics.increment("output_pii_redactions")
        notes.append(f"output_pii_redacted: {','.join(output_pii)}")
    return "; ".join(notes) or None


def _stream(
    question: str, top_k: int, pii_found: list[str], exact: QueryResponse | None = None
) -> Iterator[str]:
    """Yield SSE events for one query, ending in ``done`` or ``error``."""
    try:
        if exact:
            yield from _exact_events(exact, pii_found)
        else:
            yield from _answer_events(question, top_k, pii_found)
    except Exception as exc:
        # The 200 status is already sent, so report the failure in-band and
        # keep internal details out of the client.
        log_failure(LOGGER, logging.ERROR, "Streaming request failed", exc)
        metrics.increment("stream_errors")
        yield _sse_event({"type": "error", "message": STREAM_ERROR_MESSAGE})


def _exact_events(exact: QueryResponse, pii_found: list[str]) -> Iterator[str]:
    """A catalog answer is built from records: nothing to stream or judge."""
    response, output_pii = redact_response(exact)
    yield _sse_event({"type": "token", "content": response.answer})
    response = response.model_copy(update={"blocked_by": _notes(None, pii_found, output_pii)})
    yield _sse_event({"type": "done", "response": json.loads(response.model_dump_json())})


def _log_unfinished(model: str, query_type: str, question: str, sources, received: str) -> None:
    """Count the spend of a stream that ended early (disconnect or failure).

    The provider sends token usage only at the end, so it is estimated at about
    four characters per token. Without this, abandoned streams would not count
    towards the daily limit.
    """
    usage = TokenUsage(
        prompt_tokens=(len(render_system_prompt(sources)) + len(question)) // 4,
        completion_tokens=len(received) // 4,
    )
    cost = compute_cost(model, usage) if model in MODEL_PRICING else 0.0
    log_request(model, usage, cost, "stream_incomplete")
    metrics.increment("streams_incomplete")


def _answer_events(question: str, top_k: int, pii_found: list[str]) -> Iterator[str]:
    """Stream one generated answer.

    Interactive mode (default) sends tokens as they arrive and can only flag a
    bad answer afterwards. Strict mode (``STREAM_BUFFER_UNTIL_CHECKED=true``)
    sends nothing until every check has returned a passing verdict, and withholds
    the answer if the judge cannot give one.
    """
    strict = settings.stream_buffer_until_checked
    query_type = classify(question)
    model = select_model(query_type)
    sources = retrieve(question, top_k=top_k)
    confidence = confidence_of(sources)

    redactor = StreamRedactor()
    held: list[str] = []
    received: list[str] = []
    answer = ""
    usage = None
    cost = 0.0

    try:
        for piece in stream_completion(question, sources, model):
            if isinstance(piece, tuple):
                answer, usage, cost = piece
                break
            received.append(piece)
            if safe := redactor.feed(piece):
                if strict:
                    held.append(safe)
                else:
                    yield _sse_event({"type": "token", "content": safe})
        if usage is None:
            raise RuntimeError("model stream ended without a final result")
        log_request(model, usage, cost, query_type)
    finally:
        if usage is None:
            _log_unfinished(model, query_type, question, sources, "".join(received))

    if tail := redactor.flush():
        if strict:
            held.append(tail)
        else:
            yield _sse_event({"type": "token", "content": tail})

    reset_check_status()
    flag = reject_reason(answer)
    report = None
    if not flag:
        if report := check_catalog_claims(answer):
            flag = report.block_reason
    # The judge is skipped only when every word was checked against records.
    if not flag and not (report and report.decision == "verified"):
        flag = check_hallucination(answer, sources)
        # Read at once: each resumption of this generator has its own context.
        if strict and not flag and last_check_unverified():
            flag = "hallucination_check_unavailable"
    if strict and not flag:
        flag = is_off_topic(answer)

    if flag:
        metrics.increment("stream_answers_flagged")
        metrics.increment(f"stream_answers_flagged:{flag.split(':', 1)[0]}")
        if strict:
            corrections, _ = redact_text(catalog_corrections(report, question))
            message = SAFE_FILTERED_MESSAGE + corrections
            blocked = _safe_response(message, blocked_by=public_reason(flag))
            yield _sse_event({"type": "done", "response": json.loads(blocked.model_dump_json())})
            return
        flag, _ = redact_text(flag)
    elif settings.completeness_check:
        if extra := missing_details(question, answer):
            metrics.increment("answers_completed")
            answer += extra
            extra, _ = redact_text(extra)
            if strict:
                held.append(extra)
            else:
                yield _sse_event({"type": "token", "content": extra})

    response, output_pii = redact_response(
        QueryResponse(
            answer=answer,
            sources=sources,
            confidence=confidence,
            model=model,
            tokens=usage,
            cost_usd=cost,
        )
    )
    for token in held:
        yield _sse_event({"type": "token", "content": token})
    response = response.model_copy(update={"blocked_by": _notes(flag, pii_found, output_pii)})
    yield _sse_event({"type": "done", "response": json.loads(response.model_dump_json())})


@router.post("/query/stream", dependencies=[Depends(require_access)])
def query_stream(request: StreamQueryRequest) -> StreamingResponse:
    """Stream a FAQ answer token-by-token via Server-Sent Events.

    Input guards run before any token is emitted (injection short-circuits
    to a single ``done`` event; PII is redacted in-place). See the module
    docstring for what the output checks can and cannot do.
    """
    metrics.increment("stream_requests")
    if reason := detect_prompt_injection(request.question):
        metrics.increment("input_blocked")
        blocked = _safe_response(SAFE_BLOCKED_MESSAGE, blocked_by=reason)
        return StreamingResponse(
            _blocked_stream(blocked),
            media_type="text/event-stream",
        )
    cleaned, pii_found = detect_pii(request.question)
    exact = catalog_response(cleaned)
    if exact is None:
        require_budget()  # refuse before the stream opens, with a real status
    return StreamingResponse(
        _stream(cleaned, request.top_k, pii_found, exact),
        media_type="text/event-stream",
    )
