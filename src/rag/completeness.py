"""Make sure explicitly requested attributes of named products are answered.

If the question asks for the price of a named product and the model's answer
does not contain it, the catalog value is appended (or the attribute is
reported as not listed). No second model call, and nothing is rewritten.

This checks presence, not correctness: a wrong value stated by the model is
the groundedness judge's job.
"""

import re

from src.catalog import load_catalog, plan_query
from src.catalog.attributes import ATTRIBUTE_PATTERNS, LABELS, value_of

_MAX_PRODUCTS = 3
_NUMERIC = {
    "price", "weight", "grip_size", "length", "width", "swing_weight", "twist_weight",
    "hole_count", "compartments", "capacity", "dimensions",
}
_UNAVAILABLE = re.compile(
    r"not (listed|available|specified|mentioned|provided|included)|unavailable|no information"
    r"|(don't|do not|doesn't|does not) (have|list|include|specify|mention|provide)",
    re.IGNORECASE,
)
_PATTERNS = dict(ATTRIBUTE_PATTERNS)


def _numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _mentions(answer: str, attribute: str, value: str) -> bool:
    if attribute in _NUMERIC:
        wanted = _numbers(value.split("(")[0])
        if attribute == "dimensions":
            return wanted <= _numbers(answer)
        return bool(wanted & _numbers(answer))
    said = _words(answer)
    if attribute in ("colors", "sizes"):
        items = [_words(item) for item in value.split(",")]
        # "XS to XXL" states a size range without listing every size.
        ends = [items[0], items[-1]] if attribute == "sizes" else items
        return all(item <= said for item in ends)
    wanted = {w for w in _words(value) if len(w) > 2}
    needed = 0.3 if attribute == "care" else 0.5
    return not wanted or len(wanted & said) / len(wanted) >= needed


def _says_unavailable(answer: str, attribute: str) -> bool:
    pattern = _PATTERNS.get(attribute)
    return any(
        _UNAVAILABLE.search(sentence) and (pattern is None or pattern.search(sentence))
        for sentence in re.split(r"(?<=[.!?])\s+|\n", answer)
    )


def missing_details(question: str, answer: str) -> str:
    """Text to append to ``answer``, or "" if nothing requested is missing."""
    catalog = load_catalog()
    plan = plan_query(question, catalog)
    if not plan.named or not plan.attributes or len(plan.named) > _MAX_PRODUCTS:
        return ""
    lines = []
    for product_id in plan.named:
        product = catalog.products[product_id]
        prefix = f"{product['name']} " if len(plan.named) > 1 else ""
        for attribute in plan.attributes:
            value = value_of(product, attribute)
            if value is None:
                if not _says_unavailable(answer, attribute):
                    lines.append(f"- {prefix}{LABELS[attribute]}: not listed in the catalog")
            elif not _mentions(answer, attribute, value):
                lines.append(f"- {prefix}{LABELS[attribute]}: {value}")
    if not lines:
        return ""
    heading = "From the catalog" if len(plan.named) > 1 else (
        f"From the catalog entry for {catalog.products[plan.named[0]]['name']}"
    )
    return f"\n\n{heading}:\n" + "\n".join(lines)
