"""Classify a customer query as ``simple`` or ``complex`` using gpt-4o-mini.

A small LLM self-classification beats keyword heuristics because it
generalises to unseen phrasings. Cost is ~$0.0001 per call, which is
the price of teaching students that cheap models can be useful
infrastructure for routing decisions, not just answer generation.

To change the routing prompt, edit ``prompts/classifier.j2``. A failed call, bad JSON
or unexpected labels fall through to ``"complex"`` — the safer (more
capable, more expensive) route.
"""

import json
import logging
from pathlib import Path
from typing import Literal

from jinja2 import Environment, FileSystemLoader
from openai import OpenAI

from src import metrics
from src.config import settings
from src.cost.tracker import log_request
from src.models import TokenUsage
from src.pricing import compute_cost
from src.safe_log import log_failure

LOGGER = logging.getLogger(__name__)

QueryType = Literal["budget", "simple", "complex"]

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
# Prompts are plaintext, not HTML; explicit autoescape=False signals the
# intent (matches src/rag/generator.py).
_env = Environment(
    loader=FileSystemLoader(_PROMPTS_DIR),
    keep_trailing_newline=True,
    autoescape=False,
)

_client = OpenAI(
    api_key=settings.openai_api_key,
    base_url=settings.openai_base_url or None,
    timeout=settings.openai_timeout_s,
)


def _log_classification_cost(response) -> None:
    """Record the router's own LLM call so routing savings are net of it."""
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    if not isinstance(prompt_tokens, int) or not isinstance(completion_tokens, int):
        return
    tokens = TokenUsage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    cost = compute_cost(settings.model_simple, tokens)
    log_request(settings.model_simple, tokens, cost, "classification")


def classify(question: str) -> QueryType:
    """Return the routing label for a customer question.

    ``"budget"`` is only possible when ``MODEL_BUDGET`` is configured.

    Falls back to ``"complex"`` (the safer/more expensive route) if the
    classifier returns malformed JSON or an unexpected label — better to
    pay a bit more than to give a worse answer.
    """
    budget_enabled = bool(settings.model_budget)
    prompt = _env.get_template("classifier.j2").render(
        query=question, budget_enabled=budget_enabled
    )
    try:
        response = _client.chat.completions.create(
            model=settings.model_simple,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        # Routing is an optimisation; losing it should not lose the answer.
        log_failure(LOGGER, logging.WARNING, "Classifier call failed; routing to complex", exc)
        metrics.increment("classifier_failures")
        return "complex"
    _log_classification_cost(response)
    raw = response.choices[0].message.content or "{}"
    try:
        parsed = json.loads(raw)
        # Valid JSON that isn't an object (e.g. a bare list) has no .get().
        label = parsed.get("classification") if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        label = None

    allowed = ("budget", "simple", "complex") if budget_enabled else ("simple", "complex")
    if label not in allowed:
        return "complex"
    return label
