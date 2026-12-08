"""Turn a question into a structured catalog query, without calling a model.

The planner is deliberately conservative. It records every phrase it
understood; any other meaningful word is left in ``Plan.unknown``. A question
is only answered directly from the catalog when ``unknown`` is empty, so a
constraint the planner does not understand ("waterproof", "for beginners")
is never silently dropped. Such questions go to the model, with the products
and facts the plan did identify.

It is rule-based English. Phrasings it does not recognise fall back to the
model; they are not rejected.
"""

import re
from dataclasses import dataclass, field

from src.catalog.attributes import extract_attributes
from src.catalog.store import Catalog

_TOKEN = re.compile(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*")

# Words that appear in product names but do not identify one on their own.
_WEAK = frozenset(
    """a air all and apparel arm bag backpack ball balls ben butter bread compression cooling
    court cushion dry elongated enhance express fast gen grip head hi indoor johns lead light
    net outdoor paddle performance pickleball pickleballs pocket portable power pro pure rally
    rise roll shoes signature supreme system tape team the thirdshot labs tour up warm warrior
    elite sx 3s 4.5 16mm 14mm cfs cold weather all-court volley zone pick-up""".split()
)

_CATEGORY_WORDS = {
    "paddles": r"paddles?", "balls": r"(pickle)?balls?", "bags": r"bags?",
    "apparel": r"apparel|clothing|clothes", "shoes": r"shoes?|footwear|sneakers?",
    "accessories": r"accessor(y|ies)",
}
_ANY_PRODUCT = r"\b(products?|items?|anything|everything|store|shop|catalog(ue)?)\b"

_SUPERLATIVES: list[tuple[str, str, str]] = [
    (r"cheapest|least expensive|lowest[ -]priced?|most affordable", "price", "min"),
    (r"most expensive|priciest|highest[ -]priced?|most costly", "price", "max"),
    (r"lightest|weighs? the least", "weight", "min"),
    (r"heaviest|weighs? the most", "weight", "max"),
    (r"(the )?most compartments", "compartments", "max"),
    (r"(the )?fewest compartments", "compartments", "min"),
    (r"(largest|biggest|highest) capacity", "capacity", "max"),
    (r"(smallest|lowest) capacity", "capacity", "min"),
    (r"(the )?most holes", "hole_count", "max"),
]

# (pattern, attribute, direction) for "which of these two is ...".
_COMPARATIVES: list[tuple[str, str, str]] = [
    (r"\b(cheaper|less expensive|costs? less)\b", "price", "min"),
    (r"\b(pricier|more expensive|costs? more)\b", "price", "max"),
    (r"\b(lighter|weighs? less)\b", "weight", "min"),
    (r"\b(heavier|weighs? more)\b", "weight", "max"),
    (r"\bmore compartments\b", "compartments", "max"),
    (r"\bhow much more\b", "price", "max"),
]

_BELOW = r"under|below|less than|cheaper than|lighter than|at most|up to|no more than"
_ABOVE = r"over|above|more than|heavier than|pricier than|at least"
_NUMBER = r"\$?\s*(?P<{0}>-?\d+(?:\.\d+)?)\s*(?P<{0}_unit>oz\b|ounces?\b|dollars?\b|bucks?\b|usd\b)?"
_BETWEEN = re.compile(
    r"\bbetween\s+" + _NUMBER.format("low") + r"\s+and\s+" + _NUMBER.format("high")
)
_BOUND = re.compile(rf"\b(?P<op>{_BELOW}|{_ABOVE})\s+" + _NUMBER.format("value"))

# (pattern, specification keys searched, canonical term)
_VALUE_TERMS: list[tuple[str, tuple[str, ...], str]] = [
    (r"fib(er|re)glass([ -]faced?)?", ("face_material",), "fiberglass"),
    (r"carbon([ -]fib(er|re))?([ -]faced?)?", ("face_material",), "carbon"),
    (r"aramid([ -]faced?)?", ("face_material",), "aramid"),
    (r"foam([ -]core)?", ("core",), "foam"),
    (r"polypropylene", ("core",), "polypropylene"),
    (r"16 ?mm", ("core",), "16 mm"),
    (r"14 ?mm", ("core",), "14 mm"),
    (r"elongated", ("shape",), "elongated"),
    (r"wide[ -]?body", ("shape",), "widebody"),
    (r"hybrid", ("shape",), "hybrid"),
    (r"indoor", ("indoor_outdoor",), "indoor"),
    (r"outdoor", ("indoor_outdoor",), "outdoor"),
]

_NEGATION = re.compile(r"\b(not|no|without|except|excluding|other than|non|never)\b|n't\b")

# "aren't made with carbon fiber", "without fiberglass": the one negation answered exactly.
_EXCLUSION_LEAD = (
    r"(?:(?:aren't|are not|isn't|is not|not)\s+(?:made\s+(?:with|of|from|out of)\s+)?|without\s+)"
    r"(?:an?\s+)?"
)

# Words that carry no constraint. Anything else left over blocks a direct answer.
_FILLER = frozenset(
    """a all also am an and any are aren't at available be both by can carry catalog compare
    comparison cost costs currently do does dollar dollars each every for from get give got has
    have having here how i in is it its list look made make many me much my need of off offer on
    one ones or our please price priced prices range s sell selling show some sold tell
    than that the their them there these they this those to us use uses using versus vs we what
    what's whats which with you your shape shaped number count product products item items store
    shop anything everything piece court pickleball paddle thirdshot labs""".split()
)


@dataclass(frozen=True)
class Filter:
    attribute: str
    op: str  # "below", "above", "between", "contains", "excludes"
    low: float = 0.0
    high: float = 0.0
    term: str = ""
    keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    named: tuple[str, ...] = ()
    attributes: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    brands: tuple[str, ...] = ()
    whole_catalog: bool = False
    filters: tuple[Filter, ...] = ()
    superlative: tuple[str, str] | None = None
    comparison: tuple[str, str] | None = None
    negated: bool = False
    listing: bool = False
    invalid: str | None = None
    unknown: tuple[str, ...] = field(default=(), compare=False)

    @property
    def has_scope(self) -> bool:
        return bool(self.categories or self.brands or self.whole_catalog)

    @property
    def kind(self) -> str | None:
        """How the catalog can answer this exactly, or None if it cannot."""
        if self.negated or self.unknown:
            return None
        if self.invalid:
            return "invalid"
        if len(self.named) >= 2:
            asks_numbers = self.comparison or (
                self.listing and set(self.attributes) <= {"price", "weight"} and self.attributes
            )
            return "compare" if asks_numbers else None
        if self.named:
            return None  # single-product lookups are phrased by the model
        if self.superlative:
            # "cheapest paddle and ball" asks for one of each: leave it to the model.
            return "superlative" if len(self.categories) <= 1 else None
        if (self.has_scope or self.filters) and self.listing:
            return "list"
        return None

    def signature(self) -> tuple:
        """Everything that changes which answer is right. Used by the cache."""
        return (
            self.named, self.categories, self.brands, self.filters,
            self.superlative, self.comparison, self.negated,
        )


def _tokens(text: str) -> list[str]:
    return [t.removesuffix("'s") for t in _TOKEN.findall(text.lower())]


def _name_tokens(product: dict) -> set[str]:
    tokens = set(_tokens(f"{product['name']} {product.get('brand', '')}"))
    for token in list(tokens):
        if "-" in token:
            tokens.add(token.replace("-", ""))
            tokens.update(part for part in token.split("-") if len(part) > 3)
    return tokens


def _find_named(question: str, catalog: Catalog) -> tuple[list[str], set[str]]:
    """Products the question refers to by name, and the tokens that matched."""
    asked = _tokens(question)
    asked_set = set(asked) | {t.replace("-", "") for t in asked}
    names = {p["product_id"]: _name_tokens(p) for p in catalog.values()}
    owners: dict[str, int] = {}
    for tokens in names.values():
        for token in tokens:
            owners[token] = owners.get(token, 0) + 1

    candidates: dict[str, set[str]] = {}
    for product in catalog.values():
        key = product["product_id"]
        matched = names[key] & asked_set
        brand = set(_tokens(product.get("brand", "")))
        identifying = {
            t for t in matched if owners[t] == 1 and t not in _WEAK and not t.isdigit()
        }
        model_words = matched - brand - {"pickleball", "paddle", "bag", "ball", "balls", "shoes"}
        by_brand = bool(matched & brand) and any(len(t) > 1 for t in model_words)
        if identifying or by_brand:
            candidates[key] = matched

    # "Franklin X-40" also half-matches other Franklin products; keep the best.
    named = [
        key for key, matched in candidates.items()
        if not any(matched < other for other_key, other in candidates.items() if other_key != key)
    ]
    # Order by first mention, so answers follow the question.
    def first_mention(key: str) -> int:
        positions = [i for i, t in enumerate(asked) if t in candidates[key] or t.replace("-", "") in candidates[key]]
        distinctive = [i for i in positions if owners.get(asked[i], 2) == 1]
        return min(distinctive or positions or [len(asked)])

    named.sort(key=lambda key: (first_mention(key), key))
    used: set[str] = set()
    for key in named:
        used |= names[key]
    return named, used


def _parse_bounds(text: str) -> tuple[list[Filter], str | None, str]:
    filters: list[Filter] = []
    invalid = None

    def attribute_for(unit: str | None, op: str) -> str:
        if (unit or "").startswith(("oz", "ounce")) or op in ("lighter than", "heavier than"):
            return "weight"
        return "price"

    def between(match: re.Match) -> str:
        nonlocal invalid
        low, high = float(match["low"]), float(match["high"])
        unit = match["high_unit"] or match["low_unit"]
        if low > high:
            invalid = f"The range {low:g} to {high:g} is empty. Did you mean {high:g} to {low:g}?"
        filters.append(Filter(attribute_for(unit, ""), "between", low, high))
        return " "

    def bound(match: re.Match) -> str:
        nonlocal invalid
        value = float(match["value"])
        op = match["op"]
        attribute = attribute_for(match["value_unit"], op)
        below = bool(re.fullmatch(_BELOW, op))
        if value < 0 or (value == 0 and below):
            invalid = f"No product can have a {attribute} at or below zero. Please give a positive limit."
        filters.append(Filter(attribute, "below" if below else "above", value, value))
        return " "

    text = _BETWEEN.sub(between, text)
    text = _BOUND.sub(bound, text)
    return filters, invalid, text


def plan_query(question: str, catalog: Catalog) -> Plan:
    """Parse ``question`` against the products in ``catalog``."""
    text = " " + question.lower().replace("’", "'") + " "
    negated = bool(_NEGATION.search(text))
    named, name_tokens = _find_named(question, catalog)

    listing = bool(re.search(
        r"\b(what|which|list|show|any|are there|do you|got|how many|compare)\b", text
    )) and not re.match(r"\s*what(?:'s| is) an? ", text)  # asks for a definition

    comparison = None
    if len(named) >= 2:
        for pattern, attribute, direction in _COMPARATIVES:
            if re.search(pattern, text):
                comparison = (attribute, direction)
                text = re.sub(pattern, " ", text)
                break

    superlative = None
    for pattern, attribute, direction in _SUPERLATIVES:
        if re.search(rf"\b({pattern})\b", text):
            superlative = (attribute, direction)
            text = re.sub(rf"\b({pattern})\b", " ", text)
            break

    filters, invalid, text = _parse_bounds(text)
    attributes, text = extract_attributes(text)

    # Drop the product names before reading brands, categories and spec words.
    for token in sorted(name_tokens if named else (), key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(token)}(?:'s)?(?![\w-])", " ", text)

    categories: list[str] = []
    for category, pattern in _CATEGORY_WORDS.items():
        if re.search(rf"\b({pattern})\b", text):
            categories.append(category)
            text = re.sub(rf"\b({pattern})\b", " ", text)
    brands: list[str] = []
    if not named:
        for brand in sorted({p.get("brand", "") for p in catalog.values()}, key=len, reverse=True):
            if brand and re.search(rf"(?<![\w-]){re.escape(brand.lower())}(?![\w-])", text):
                brands.append(brand)
                text = re.sub(rf"(?<![\w-]){re.escape(brand.lower())}(?:'s)?(?![\w-])", " ", text)

    if categories == ["paddles"]:
        for pattern, keys, term in _VALUE_TERMS:
            excluded = rf"\b{_EXCLUSION_LEAD}(?:{pattern})\b"
            if keys[0] in ("face_material", "shape") and re.search(excluded, text):
                filters.append(Filter(keys[0], "excludes", term=term, keys=keys))
                text = re.sub(excluded, " ", text)
                # Any other negation in the question still sends it to the model.
                negated = bool(_NEGATION.search(text))

    for pattern, keys, term in _VALUE_TERMS:
        if re.search(rf"\b({pattern})\b", text):
            filters.append(Filter(keys[0], "contains", term=term, keys=keys))
            text = re.sub(rf"\b({pattern})\b", " ", text)
    if any(f.op in ("contains", "excludes") for f in filters):
        text = re.sub(r"\b(balls?|faces?|cores?)\b", " ", text)
        attributes = [a for a in attributes if a not in ("face_material", "core")]

    whole_catalog = bool(re.search(_ANY_PRODUCT, text)) and not categories
    unknown = tuple(t for t in _tokens(text) if t not in _FILLER and not (t in name_tokens and named))

    return Plan(
        named=tuple(named),
        attributes=tuple(attributes),
        categories=tuple(categories),
        brands=tuple(sorted(brands)),
        whole_catalog=whole_catalog,
        filters=tuple(filters),
        superlative=superlative,
        comparison=comparison,
        negated=negated,
        listing=listing,
        invalid=invalid,
        unknown=unknown,
    )
