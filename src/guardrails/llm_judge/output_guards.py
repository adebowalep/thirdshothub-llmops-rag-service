"""Output-side validators using an LLM judge.

Replaces ``FactualConsistency`` (NLI) for hallucination detection. The
NLI scanner had structurally high false-positive rates on paragraph-
level RAG output (40% FPR on grounded answers — see
``docs/verifications/2026-04-29-factuality-threshold-tuning.md``). This
module asks gpt-4o-mini directly: "does this answer follow from the
source?" The model's answer-paraphrase-source semantics handles the
cases NLI failed on (numeric paraphrases, comparisons, refusals).

Trade-offs:

- +1 LLM call per ``/query`` (~1–2s latency, ~$0.0002 per request).
- Cost-log gets a second entry per request with
  ``query_type="hallucination_check"`` so the additional spend is
  visible in ``data/cost_log.jsonl``.
- **Fail-open**: any error (network, rate limit, JSON parse, missing
  field) returns ``None`` — the answer flows through unblocked. The
  failure is logged and counted (``judge_failures`` in ``/metrics``).
  Set ``JUDGE_FAIL_CLOSED=true`` to block instead.

``is_off_topic`` is re-exported from ``src.guardrails.llm_guard`` —
that scanner (BanTopics zero-shot) works fine and didn't need
replacing. Keeping the import here so ``src.gateway.routes`` imports
both names from a single module.
"""

import json
import logging
import re
from contextvars import ContextVar
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from openai import OpenAI

from src import metrics
from src.config import settings
from src.cost.tracker import log_request
from src.guardrails.llm_guard.output_guards import is_off_topic
from src.models import Source, TokenUsage
from src.pricing import compute_cost
from src.safe_log import describe, log_failure

LOGGER = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"
_env = Environment(
    loader=FileSystemLoader(_PROMPTS_DIR),
    keep_trailing_newline=True,
    autoescape=False,
)

_MARKER = re.compile(r"<{2,}\s*/?\s*(?:BEGIN|END)[_ ](?:SOURCE|ANSWER)\s*>{2,}", re.IGNORECASE)

_client = OpenAI(
    api_key=settings.openai_api_key,
    base_url=settings.openai_base_url or None,
    timeout=settings.openai_timeout_s,
)

__all__ = ["check_hallucination", "is_off_topic", "last_check_unverified", "reset_check_status"]

# Per request: did the most recent check fail to reach a verdict?
_unverified: ContextVar[bool] = ContextVar("judge_unverified", default=False)


def reset_check_status() -> None:
    """Call before checking a new answer."""
    _unverified.set(False)


def last_check_unverified() -> bool:
    """True if the last answer was passed or blocked without a real verdict."""
    return _unverified.get()


def _judge_unavailable() -> str | None:
    """Apply the configured failure policy and make the failure countable."""
    metrics.increment("judge_failures")
    _unverified.set(True)
    if settings.judge_fail_closed:
        return "hallucination_check_unavailable"
    return None


def check_hallucination(answer: str, sources: list[Source]) -> str | None:
    """Return a block-reason string if the LLM judge says the answer
    isn't supported by the sources. Return ``None`` to pass.

    Empty ``sources`` is not the scanner's concern — the upstream
    confidence check handles unretrieved queries — so we mirror the
    behaviour of the NLI variant and return ``None``. Any error inside
    the judge call is logged at WARN and treated as a pass (fail-open).
    """
    _unverified.set(False)
    if not sources:
        return None

    source_text = " ".join(s.chunk_text for s in sources)
    prompt = _env.get_template("judge.j2").render(
        source=_MARKER.sub("[marker removed]", source_text),
        answer=_MARKER.sub("[marker removed]", answer),
    )
    # A checker should give the same verdict twice. Other model families may
    # reject the parameter, which would disable the check, so it is not sent.
    steady = {"temperature": 0} if settings.model_simple.startswith("gpt-4") else {}

    try:
        response = _client.chat.completions.create(
            model=settings.model_simple,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            **steady,
        )
    except Exception as exc:
        log_failure(LOGGER, logging.WARNING, "LLM judge call failed", exc)
        return _judge_unavailable()

    raw = response.choices[0].message.content or "{}"
    try:
        parsed = json.loads(raw)
        verdict = parsed["verdict"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        # The raw reply can quote the answer being checked: log its size only.
        LOGGER.warning(
            "LLM judge returned an unparseable response (%d chars): %s", len(raw), describe(exc)
        )
        metrics.increment("judge_invalid_responses")
        return _judge_unavailable()

    # Log the cost regardless of verdict — we paid for the call.
    usage = TokenUsage(
        prompt_tokens=response.usage.prompt_tokens,
        completion_tokens=response.usage.completion_tokens,
    )
    cost = compute_cost(settings.model_simple, usage)
    log_request(settings.model_simple, usage, cost, "hallucination_check")

    if verdict == "NOT_SUPPORTED":
        reason = parsed.get("reason", "judge marked answer as not supported")
        return f"hallucination: {reason}"
    if verdict != "SUPPORTED":
        metrics.increment("judge_invalid_responses")
        return _judge_unavailable()
    return None
