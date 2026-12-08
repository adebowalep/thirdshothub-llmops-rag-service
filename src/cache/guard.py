"""Reject semantic-cache hits whose questions are about different things.

Embedding similarity alone can't separate "weight of the Selkirk AMPED S2"
from "weight of the Selkirk Vanguard": the sentences are nearly identical.
These checks run after the similarity threshold and can only turn a hit into a
miss, never the reverse:

1. Product identity and constraints, resolved against the catalog (so
   lowercase names count, and "under $150" differs from "under $200").
2. Requested attributes: when both questions ask for specific attributes, the
   cached one must cover this one's; a narrow answer never serves a general
   question. (The lookup also checks the cached answer contains the values.)
3. A lexical fallback for names the catalog does not know.

It is still a heuristic: two questions can differ in ways no rule here sees.
"""

import logging
import re

from src.catalog import load_catalog, plan_query
from src.catalog.attributes import extract_attributes
from src.safe_log import log_failure

LOGGER = logging.getLogger(__name__)

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")
# Wordings the attribute registry treats as superlatives or use-cases.
_EXTRA_ATTRIBUTES = {
    "price": re.compile(r"\b(expensive|cheap\w*|how much (is|are|for))\b", re.IGNORECASE),
    "weight": re.compile(r"\b(light(er|est)?|ounces|oz)\b", re.IGNORECASE),
    "care": re.compile(r"\b(stored?|storage|cleaned|washable)\b", re.IGNORECASE),
    "capacity": re.compile(r"\b(holds?|fits?)\b", re.IGNORECASE),
}


def _identity_tokens(question: str) -> set[str]:
    """Tokens that look like part of a product name or model number."""
    found: set[str] = set()
    for index, token in enumerate(_TOKEN.findall(question)):
        has_digit = any(c.isdigit() for c in token)
        is_acronym = len(token) > 1 and token.isupper()
        is_proper = index > 0 and token[0].isupper() and len(token) > 1
        if has_digit or is_acronym or is_proper:
            found.add(token.lower().removesuffix("'s"))
    return found


def _attributes(question: str) -> set[str]:
    found = set(extract_attributes(question)[0])
    found.update(name for name, p in _EXTRA_ATTRIBUTES.items() if p.search(question))
    return found


def _signature(question: str, catalog) -> tuple:
    plan = plan_query(question, catalog)
    signature = plan.signature()
    if plan.named:
        # The products are already fixed, so "Frostline ball" and "the Frostline
        # balls" must not differ just because one of them also names a category.
        signature = (signature[0], (), *signature[2:])
    return signature


def _constraints_differ(asked: str, cached: str) -> bool:
    try:
        catalog = load_catalog()
        return _signature(asked, catalog) != _signature(cached, catalog)
    except Exception as exc:  # cannot tell: a miss only costs one model call
        log_failure(LOGGER, logging.WARNING, "Cache constraint check failed", exc)
        return True


def conflicts(asked: str, cached: str) -> bool:
    """True when ``cached`` should not answer ``asked``."""
    if asked.strip().lower() == cached.strip().lower():
        return False
    a, b = _identity_tokens(asked), _identity_tokens(cached)
    # Each side names something the other doesn't: different products.
    if (a - b) and (b - a):
        return True
    if _constraints_differ(asked, cached):
        return True
    wanted, answered = _attributes(asked), _attributes(cached)
    if wanted and answered:
        return not wanted <= answered
    return bool(answered and not wanted)
