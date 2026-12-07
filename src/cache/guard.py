"""Reject semantic-cache hits whose questions are about different things.

Embedding similarity alone can't separate "weight of the Selkirk AMPED S2"
from "weight of the Selkirk Vanguard": the sentences are nearly identical.
This lexical check runs after the similarity threshold and can only turn a
hit into a miss, never the reverse.

It is a heuristic. All-lowercase product names carry no signal here, and
negations ("is it NOT waterproof") are not detected.
"""

import re

_ATTRIBUTES: dict[str, re.Pattern] = {
    name: re.compile(pattern, re.IGNORECASE)
    for name, pattern in {
        "price": r"\b(price[ds]?|costs?|expensive|cheap\w*|how much (is|are|for))\b",
        "weight": r"\b(weight|weighs?|heavy|heavier|light(er|est)?|ounces|oz)\b",
        "care": r"\b(clean\w*|care|wash\w*|maintain\w*|stored?|storage)\b",
        "face": r"\b(face|surface)\b",
        "core": r"\bcore\b",
        "size": r"\b(sizes?|grip|length|width|dimensions?)\b",
        "color": r"\bcolou?rs?\b",
        "capacity": r"\b(capacity|holds?|fits?|compartments?)\b",
    }.items()
}

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")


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
    return {name for name, pattern in _ATTRIBUTES.items() if pattern.search(question)}


def conflicts(asked: str, cached: str) -> bool:
    """True when ``cached`` should not answer ``asked``."""
    a, b = _identity_tokens(asked), _identity_tokens(cached)
    # Each side names something the other doesn't: different products.
    # A subset ("Selkirk AMPED" vs "Selkirk AMPED S2") is allowed.
    if (a - b) and (b - a):
        return True
    x, y = _attributes(asked), _attributes(cached)
    return bool(x and y and not (x & y))
