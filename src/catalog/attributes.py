"""Product attributes a customer can ask for, and how to read them.

One registry serves query planning, answer-completeness checks and the cache,
so the three cannot disagree about what a question asks for.
"""

import re

# Order matters: compound names are matched (and blanked) before their parts,
# so "swing weight" is not also read as "weight".
_PATTERNS: list[tuple[str, str]] = [
    ("swing_weight", r"swing[ -]?weight"),
    ("twist_weight", r"twist[ -]?weight"),
    ("grip_size", r"grip size"),
    ("face_material", r"face materials?|\bfaces?\b|\bsurface\b"),
    ("hole_count", r"hole count|(how many )?\bholes?\b"),
    ("price", r"\bprices?\b|\bpriced\b|\bcosts?\b|how much (more )?(is|are|for)\b|\bcheaper\b|\bpricier\b|more expensive|less expensive"),
    ("weight", r"\bweights?\b|\bweighs?\b|\bheavy\b|\bheavier\b|\blighter\b|\bheft\b"),
    ("core", r"\bcores?( materials?)?\b"),
    ("shape", r"\bshape\b"),
    ("length", r"\blength\b"),
    ("width", r"\bwidth\b"),
    ("compartments", r"\bcompartments?\b"),
    ("capacity", r"\bcapacity\b"),
    ("colors", r"\bcolou?r( options)?s?\b"),
    ("sizes", r"\bsizes?\b"),
    ("dimensions", r"\bdimensions?\b"),
    ("material", r"\bmaterials?\b|made (of|from|with)\b|\bfabric\b"),
    ("cushioning", r"\bcushion(ing)?\b"),
    ("closure", r"\bclosure\b"),
    ("care", r"\bclean(ing)?\b|\bcare\b|\bwash(ing)?\b|\bmaintain\b"),
]
ATTRIBUTE_PATTERNS = [(name, re.compile(p, re.IGNORECASE)) for name, p in _PATTERNS]

LABELS = {
    "swing_weight": "Swing weight", "twist_weight": "Twist weight", "grip_size": "Grip size",
    "face_material": "Face material", "hole_count": "Holes", "price": "Price", "weight": "Weight",
    "core": "Core", "shape": "Shape", "length": "Length", "width": "Width",
    "compartments": "Compartments", "capacity": "Capacity", "colors": "Colours", "sizes": "Sizes",
    "dimensions": "Dimensions", "material": "Material", "cushioning": "Cushioning",
    "closure": "Closure", "care": "Care", "indoor_outdoor": "Use",
}

_SPEC_KEYS = {
    "colors": ("color_options", "color"),
    "sizes": ("sizes_available", "size_range", "sizes"),
}


def extract_attributes(question: str) -> tuple[list[str], str]:
    """Return ``(attributes asked for, question with those phrases blanked)``."""
    found: list[str] = []
    remaining = question
    for name, pattern in ATTRIBUTE_PATTERNS:
        if pattern.search(remaining):
            found.append(name)
            remaining = pattern.sub(" ", remaining)
    return found, remaining


def format_price(price: float) -> str:
    return f"${price:,.2f}"


def value_of(product: dict, attribute: str) -> str | None:
    """Catalog value as display text, or None when the catalog does not list it."""
    if attribute == "price":
        price = product.get("price")
        return format_price(price) if isinstance(price, (int, float)) else None
    if attribute == "care":
        return product.get("care_instructions") or None
    specs = product.get("specifications", {})
    for key in _SPEC_KEYS.get(attribute, (attribute,)):
        value = specs.get(key)
        if value not in (None, "", []):
            return ", ".join(map(str, value)) if isinstance(value, list) else str(value)
    if attribute == "material":
        # Paddles list a face and a core rather than one material.
        parts = [f"{LABELS[k].lower()}: {specs[k]}" for k in ("face_material", "core") if specs.get(k)]
        return "; ".join(parts) or None
    return None


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numeric_range(product: dict, attribute: str) -> tuple[float, float] | None:
    """``(low, high)`` for a numeric attribute. "8.0-8.3 oz" is a range.

    Weights are normalised to ounces.
    """
    if attribute == "price":
        price = product.get("price")
        return (float(price), float(price)) if isinstance(price, (int, float)) else None
    value = value_of(product, attribute)
    if value is None:
        return None
    text = value.split("(")[0]  # drop notes such as "(men's size 10)"
    ranged = re.match(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", text)
    single = _NUMBER.search(text)
    if ranged:
        low, high = float(ranged[1]), float(ranged[2])
    elif single:
        low = high = float(single[0])
    else:
        return None
    if attribute == "weight" and re.search(r"\blbs?\b", text):
        low, high = low * 16, high * 16
    return low, high
