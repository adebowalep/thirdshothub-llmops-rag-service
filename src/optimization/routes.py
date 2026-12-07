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
tokens already sent. With ``STREAM_BUFFER_UNTIL_CHECKED=true`` nothing is
sent until the same output checks as ``/query`` pass, which gives up the
time-to-first-token benefit.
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
from src.guardrails.llm_guard.input_guards import detect_pii, detect_prompt_injection
from src.guardrails.llm_judge.output_guards import check_hallucination, is_off_topic
from src.guardrails.redaction import StreamRedactor, redact_response, redact_text
from src.guardrails.wrapper import (
    SAFE_BLOCKED_MESSAGE,
    SAFE_FILTERED_MESSAGE,
    _safe_response,
)
from src.models import QueryResponse
from src.optimization.streaming import stream_completion
from src.rag.completeness import missing_details
from src.rag.retriever import confidence_of, retrieve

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
    except Exception:
        # The 200 status is already sent, so report the failure in-band and
        # keep internal details out of the client.
        LOGGER.exception("Streaming request failed")
        metrics.increment("stream_errors")
        yield _sse_event({"type": "error", "message": STREAM_ERROR_MESSAGE})


def _exact_events(exact: QueryResponse, pii_found: list[str]) -> Iterator[str]:
    """A catalog answer is built from records: nothing to stream or judge."""
    response, output_pii = redact_response(exact)
    yield _sse_event({"type": "token", "content": response.answer})
    response = response.model_copy(update={"blocked_by": _notes(None, pii_found, output_pii)})
    yield _sse_event({"type": "done", "response": json.loads(response.model_dump_json())})


def _answer_events(question: str, top_k: int, pii_found: list[str]) -> Iterator[str]:
    buffered = settings.stream_buffer_until_checked
    query_type = classify(question)
    model = select_model(query_type)
    sources = retrieve(question, top_k=top_k)
    confidence = confidence_of(sources)

    redactor = StreamRedactor()
    held: list[str] = []
    answer = ""
    usage = None
    cost = 0.0

    for piece in stream_completion(question, sources, model):
        if isinstance(piece, tuple):
            answer, usage, cost = piece
            break
        if safe := redactor.feed(piece):
            if buffered:
                held.append(safe)
            else:
                yield _sse_event({"type": "token", "content": safe})
    if tail := redactor.flush():
        if buffered:
            held.append(tail)
        else:
            yield _sse_event({"type": "token", "content": tail})

    log_request(model, usage, cost, query_type)

    flag = check_hallucination(answer, sources)
    if buffered and not flag:
        flag = is_off_topic(answer)
    if flag:
        metrics.increment("stream_answers_flagged")
        flag, _ = redact_text(flag)
    elif settings.completeness_check:
        if extra := missing_details(question, answer):
            metrics.increment("answers_completed")
            answer += extra
            extra, _ = redact_text(extra)
            if buffered:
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
    if buffered and flag:
        response = _safe_response(SAFE_FILTERED_MESSAGE, blocked_by=flag)
    else:
        for token in held:
            yield _sse_event({"type": "token", "content": token})
        notes = _notes(flag, pii_found, output_pii)
        response = response.model_copy(update={"blocked_by": notes})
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
