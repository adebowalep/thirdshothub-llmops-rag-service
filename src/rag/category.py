"""Infer a single product category from a question, for filtered retrieval.

Returns ``None`` unless exactly one category is named, so a question such as
"how many paddles fit in the duffel?" is left unfiltered. Opt-in through
``RETRIEVAL_CATEGORY_FILTER``; see docs/RESULTS.md for its offline measurement.
"""

import re

_CATEGORY_WORDS: dict[str, str] = {
    "paddles": r"paddles?",
    "balls": r"balls?",
    "bags": r"bags?|backpacks?|duffels?|slings?",
    "apparel": r"tees?|shirts?|shorts|skorts?|visors?|hoodies?|apparel|clothing",
    "accessories": r"overgrips?|lead tape|net|hopper|sleeve",
    "shoes": r"shoes?",
}
_PATTERNS = {
    name: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for name, words in _CATEGORY_WORDS.items()
}


def infer_category(question: str) -> str | None:
    found = [name for name, pattern in _PATTERNS.items() if pattern.search(question)]
    return found[0] if len(found) == 1 else None
