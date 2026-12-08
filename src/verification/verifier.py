"""Check the catalog-verifiable claims in a generated answer. No model calls.

The checker is rule-based and deliberately narrow. It says CONTRADICTED only
when catalog records disprove a claim it has parsed completely. Anything it
cannot parse is left to the LLM judge, and an answer is VERIFIED only when every
word in it is accounted for.
"""

import re

from src.catalog.attributes import LABELS, format_price, numeric_range, value_of
from src.catalog.store import Catalog, load_catalog
from src.verification.claims import CONTRADICTED, INSUFFICIENT, SUPPORTED, Claim, Report
from src.verification.mentions import TOKEN, Mention, find_mentions, normalise

_ATTRIBUTE_NAMES = {**LABELS, "handle_length": "Handle length", "diameter": "Diameter"}

_CATEGORY_NOUNS = {
    "paddles": r"paddles?", "shoes": r"shoes?|footwear|sneakers?", "balls": r"balls?|pickleballs",
    "bags": r"bags?", "apparel": r"apparel|clothing", "accessories": r"accessory|accessories",
}
_NOUN = re.compile(
    r"\b(?:" + "|".join(f"(?P<{c}>{p})" for c, p in _CATEGORY_NOUNS.items()) + r")\b", re.IGNORECASE
)
_SHAPES = {"widebody": r"wide[- ]?body", "elongated": r"elongated", "hybrid": r"hybrid",
           "standard": r"standard"}
_SHAPE = re.compile(r"\b(?:" + "|".join(f"(?P<{s}>{p})" for s, p in _SHAPES.items()) + r")\b", re.IGNORECASE)

_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNITS = r"oz\b|ounces?\b|lbs?\b|pounds?\b|grams?\b|g\b|inches\b|inch\b|in\b|cm\b|mm\b|lit(?:er|re)s?\b|L\b|holes?\b|compartments?\b"
_VALUE = re.compile(
    rf"(?P<money>\$\s?)?(?P<low>{_NUMBER})(?:\s?[-–]\s?(?P<high>{_NUMBER}))?"
    rf"(?:(?:\s|-)?(?P<unit>{_UNITS}))?(?P<usd>\s?(?:USD|dollars?)\b)?",
    re.IGNORECASE,
)
_NEGATION = re.compile(r"\b(?:not|no|none|nothing|never|neither|without)\b|n['’]t\b", re.IGNORECASE)
_HEDGE = re.compile(r"\b(?:about|around|roughly|approximately|nearly|almost|just|some|typically)\b|~", re.IGNORECASE)

_BOUND = re.compile(
    r"\b(?P<op>under|below|less than|cheaper than|lighter than|at most|up to|no more than|over|above|"
    r"more than|heavier than|pricier than|at least|exceed(?:s|ing)?)\s+"
    rf"(?P<money>\$\s?)?(?P<value>{_NUMBER})(?:\s?(?P<unit>oz\b|ounces?\b|lbs?\b|dollars?\b|USD\b))?",
    re.IGNORECASE,
)
_BETWEEN = re.compile(
    rf"\b(?:between|from)\s+(?P<money>\$\s?)?(?P<low>{_NUMBER})\s?(?:oz)?\s+(?:and|to)\s+\$?\s?"
    rf"(?P<high>{_NUMBER})(?:\s?(?P<unit>oz\b|ounces?\b))?",
    re.IGNORECASE,
)

_SUPERLATIVE = re.compile(
    r"\b(?:(?P<price_min>cheapest|least expensive|most affordable|lowest[- ]priced)|"
    r"(?P<price_max>most expensive|priciest|highest[- ]priced)|"
    r"(?P<weight_min>lightest)|(?P<weight_max>heaviest)|"
    r"(?P<width_max>widest)|(?P<width_min>narrowest)|"
    r"(?P<length_max>longest)|(?P<length_min>shortest))\b",
    re.IGNORECASE,
)
_NOTHING_BEATS = re.compile(
    r"\b(?:no|nothing)\b.{0,40}?\b(?:(?P<price_min>cheaper)|(?P<price_max>pricier|more expensive)|"
    r"(?P<weight_min>lighter)|(?P<weight_max>heavier)) than\b",
    re.IGNORECASE,
)
_COMPARATIVE = re.compile(
    r"\b(?:(?P<price_min>cheaper|less expensive|costs? less)|"
    r"(?P<price_max>pricier|more expensive|costs? more)|"
    r"(?P<weight_min>lighter|weighs? less)|(?P<weight_max>heavier|weighs? more)|"
    r"(?P<width_max>wider)|(?P<width_min>narrower)|(?P<length_max>longer)|(?P<length_min>shorter))\b",
    re.IGNORECASE,
)
_COMMITMENT = re.compile(
    r"\b(?P<term>warrant(?:y|ies)|guaranteed?|money[- ]back|refunds?|free (?:shipping|replacements?|returns?)|"
    r"ships? (?:for )?free|lifetime)\b",
    re.IGNORECASE,
)
_NOT_A_PROMISE = re.compile(
    r"\b(?:not|no|cannot|unsure|unknown|check\w*|contact\w*|ask\w*|recommend\w*|if you|information|"
    r"specifics|mention\w*|policy)\b|n['’]t\b",
    re.IGNORECASE,
)

_PROMISES = re.compile(
    r"\b(?:comes? with|includes?|offers?|carries|has|have|covered|backed|ships?|there(?:'s| is| are)|"
    r"you (?:get|will get)|enjoy)\b", re.IGNORECASE
)

# Words that may sit between "cheapest" and the thing being ranked.
_RANK_WORDS = frozenset(
    """a an the of our your pair option model one priced price listed available current currently
    we stock sell carry offer in catalog range store is that that's heaviest lightest""".split()
)

_COMPLETE_LEAD = re.compile(
    r"\b(?:here are|these are|we (?:stock|carry|have|sell|offer)|the following|"
    r"there (?:are|is)|only)\b|^\W*(?:paddles|shoes|balls|bags|accessories)\b", re.IGNORECASE
)
_PARTIAL_LEAD = re.compile(
    r"\b(?:some|include[sd]?|including|such as|for example|e\.g|a few|popular|top|options?|"
    r"consider|recommend|like)\b", re.IGNORECASE
)

# Words that assert nothing. Negations, hedges and superlatives are never here.
_FILLER = frozenset(
    """a an and also are as at be both by catalog currently dollars each for from has have here in
    is it its listed model of on one option or our pair priced price prices retail shape that
    that's the their them there these they this those to we weighs weigh weighing weight weights
    width length measures costs cost usd what which with you your come comes ounces oz inches
    sure yes following product products item items compare compared two between than""".split()
)
# Turns of phrase that assert nothing. Their words are not filler on their own:
# "is in stock" or "is available" is a claim the catalog cannot check.
_PHRASES = re.compile(
    r"\bwe (?:currently )?(?:stock|sell|carry|offer)\b|\bin (?:our|the) (?:catalog|range|store)\b",
    re.IGNORECASE,
)


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def _clean(answer: str) -> str:
    """Drop markdown emphasis and heading marks; keep lines, bullets and tables."""
    text = re.sub(r"\*\*|__|`|(?m:^\s{0,3}#{1,6}\s)", "", answer)
    return text.replace("’", "'")


def _show(low: float, high: float, attribute: str) -> str:
    if attribute == "price":
        return format_price(low)
    unit = {"weight": " oz", "capacity": " L", "hole_count": " holes", "compartments": " compartments"}.get(attribute, " in")
    return f"{low:g}{unit}" if low == high else f"{low:g}-{high:g}{unit}"


class _Checker:
    def __init__(self, answer: str, catalog: Catalog) -> None:
        self.catalog = catalog
        self.text = _clean(answer)
        self.claims: list[Claim] = []
        self.used: list[tuple[int, int]] = []
        self.scopes: set[str] = set()  # categories a threshold claim was checked over
        self.mentions = find_mentions(self.text, catalog)

    # --- bookkeeping -----------------------------------------------------

    def add(self, kind, status, products=(), attribute="", claimed="", evidence="", code="", scope=()):
        self.claims.append(Claim(
            f"c{len(self.claims) + 1}", kind, status, tuple(products), attribute, claimed, evidence, code,
            scope,
        ))

    def use(self, start: int, end: int) -> None:
        self.used.append((start, end))

    def product(self, product_id: str) -> dict:
        return self.catalog.products[product_id]

    def fact(self, product_id: str, attribute: str) -> str:
        product = self.product(product_id)
        value = value_of(product, attribute) or "not listed"
        return f"{product['name']}: {_ATTRIBUTE_NAMES.get(attribute, attribute).lower()} {value}"

    def in_scope(self, category: str, shape: str | None, brand: str | None = None) -> list[dict]:
        return [
            p for p in self.catalog.values()
            if p.get("category") == category
            and (shape is None or str(p.get("specifications", {}).get("shape", "")).lower() == shape)
            and (brand is None or p.get("brand") == brand)
        ]

    def borderline(self, category: str) -> set[str]:
        """Products a shopper may count in a category the catalog files elsewhere."""
        if category != "bags":
            return set()
        return {p["product_id"] for p in self.catalog.values()
                if p.get("category") != "bags" and re.search(r"\b(backpack|bag|duffel)\b", p["name"], re.I)}

    def brand_in(self, sentence: str, offset: int) -> str | None:
        """A brand used as a qualifier ("Selkirk paddles"), not as part of a product name."""
        for brand in sorted({p.get("brand", "") for p in self.catalog.values()}, key=len, reverse=True):
            for match in re.finditer(rf"(?<![\w-]){re.escape(brand)}(?![\w-])", sentence, re.IGNORECASE):
                if not any(m.start <= offset + match.start() < m.end for m in self.mentions):
                    self.use(offset + match.start(), offset + match.end())
                    return brand
        return None

    def unmodelled(self, phrase: str, offset: int, brand: str | None) -> bool:
        """True if ``phrase`` holds a restriction such as "waterproof" or "beginner"."""
        for match in TOKEN.finditer(phrase):
            word = normalise(match.group())
            if any(m.start <= offset + match.start() < m.end for m in self.mentions):
                continue
            if word in _RANK_WORDS or _NOUN.fullmatch(word) or _SHAPE.fullmatch(word):
                continue
            if brand and word in brand.lower().split():
                continue
            if word in ("pickleball",):
                continue
            return True
        return False

    def mentions_in(self, start: int, end: int) -> list[Mention]:
        return [m for m in self.mentions if start <= m.start < end]

    def scope_of(self, sentence: str, offset: int) -> tuple[str | None, str | None]:
        """Category and shape named in a sentence, ignoring words inside product names."""
        masked = list(sentence)
        for mention in self.mentions_in(offset, offset + len(sentence)):
            for i in range(mention.start - offset, min(mention.end - offset, len(masked))):
                masked[i] = " "
        masked = "".join(masked)
        categories = {m.lastgroup for m in _NOUN.finditer(masked)}
        if "paddles" in categories:
            categories.discard("balls")  # "pickleball paddle"
        shapes = {m.lastgroup for m in _SHAPE.finditer(masked)}
        if re.search(r"\bpair\b", masked, re.IGNORECASE) and not categories:
            categories = {"shoes"}
        category = next(iter(categories)) if len(categories) == 1 else None
        shape = next(iter(shapes)) if len(shapes) == 1 else None
        if shape and category is None and not categories:
            category = "paddles"
        return category, shape

    # --- numbers about one product ---------------------------------------

    def compare_value(self, product_id, attribute, low, high, hedged) -> None:
        listed = numeric_range(self.product(product_id), attribute)
        claimed = _show(low, high, attribute)
        if listed is None:
            self.add("attribute", INSUFFICIENT, [product_id], attribute, claimed, code="not_in_catalog")
            return
        slack = max(0.05 * listed[1], 0.05) if hedged else 0.005
        if abs(low - listed[0]) <= slack and abs(high - listed[1]) <= slack:
            self.add("attribute", SUPPORTED, [product_id], attribute, claimed, self.fact(product_id, attribute))
        elif listed[0] - slack <= low and high <= listed[1] + slack:
            self.add("attribute", INSUFFICIENT, [product_id], attribute, claimed, code="within_listed_range")
        elif hedged:
            self.add("attribute", INSUFFICIENT, [product_id], attribute, claimed, code="approximate_value")
        else:
            self.add("attribute", CONTRADICTED, [product_id], attribute, claimed,
                     self.fact(product_id, attribute), "wrong_value")

    def attribute_for(self, match: re.Match, clause: str, position: int) -> tuple[str | None, float]:
        """``(attribute, factor to the catalog's unit)`` for a number in a clause."""
        unit = (match["unit"] or "").lower()
        if other := re.search(r"\b(swing|twist)[ -]?weight[^.]{0,20}$", clause[:position], re.IGNORECASE):
            return f"{other[1].lower()}_weight", 1.0
        if match["money"] or match["usd"]:
            return "price", 1.0
        if unit.startswith(("oz", "ounce")):
            return "weight", 1.0
        if unit.startswith(("lb", "pound")):
            return "weight", 16.0
        if unit in ("g", "gram", "grams"):
            return "weight", 1 / 28.3495
        if unit.startswith(("liter", "litre")) or unit == "l":
            return "capacity", 1.0
        if unit.startswith("hole"):
            return "hole_count", 1.0
        if unit.startswith("compartment"):
            return "compartments", 1.0
        if unit in ("in", "inch", "inches", "cm"):
            factor = 1 / 2.54 if unit == "cm" else 1.0
            before, after = clause[:position].lower(), clause[position + len(match.group()):].lower()
            label = re.search(r"(handle length|grip size|length|width|diameter)\W*$", before)
            word = label[1] if label else None
            if word is None:
                next_word = re.match(r"\W*(long|wide|in length|in width)", after)
                word = next_word[1] if next_word else None
            if word is None:
                cues = re.findall(r"\b(handle|grip|length|long|width|wide|diameter)\b", before)
                word = cues[-1] if cues else None
            if word is None:
                return None, 1.0
            if "handle" in before and word in ("length", "long", "handle"):
                return "handle_length", factor
            return {"long": "length", "length": "length", "in length": "length", "wide": "width",
                    "width": "width", "in width": "width", "diameter": "diameter",
                    "grip": "grip_size", "grip size": "grip_size", "handle length": "handle_length",
                    "handle": "handle_length"}.get(word), factor
        return None, 1.0

    def check_values(self, clause: str, offset: int, product_id: str) -> None:
        bounds = [m.span() for m in (*_BOUND.finditer(clause), *_BETWEEN.finditer(clause))]
        for match in _VALUE.finditer(clause):
            if any(s <= match.start() < e for s, e in bounds):
                continue
            if any(m.start <= offset + match.start() < m.end for m in self.mentions):
                continue  # a number inside a product name
            attribute, factor = self.attribute_for(match, clause, match.start())
            if attribute is None:
                continue
            if re.match(r"\s*(?:more|less|cheaper|pricier|gap|difference)\b", clause[match.end():]):
                continue  # a difference between two products, checked as a comparison
            low = _number(match["low"]) * factor
            high = _number(match["high"]) * factor if match["high"] else low
            if factor != 1.0:
                low, high = round(low, 1), round(high, 1)
            before = clause[:match.start()]
            if _NEGATION.search(before[-25:]):
                continue
            self.compare_value(product_id, attribute, low, high, bool(_HEDGE.search(before[-20:])))
            self.use(offset + match.start(), offset + match.end())
            if attribute in ("length", "width", "handle_length"):
                if suffix := re.match(r"\s*(?:long|wide)\b", clause[match.end():]):
                    self.use(offset + match.end(), offset + match.end() + suffix.end())
            self.use_size_note(clause, offset, match.end(), product_id)

    def use_size_note(self, clause, offset, after, product_id) -> None:
        """"(men's size 10)" copied from the catalog is not a further claim."""
        listed = re.search(r"\(([^)]*)\)", value_of(self.product(product_id), "weight") or "")
        note = re.match(r"\s*\(([^)]*)\)", clause[after:])
        if listed and note and note[1].lower() == listed[1].lower():
            self.use(offset + after, offset + after + note.end())

    def check_shape(self, clause: str, offset: int, product_id: str) -> None:
        pattern = re.compile(
            rf"(?:\bshape\s*[:|]\s*|\b(?:is|it's)\s+(?P<neg>not\s+)?(?:an?\s+)?){_SHAPE.pattern[2:]}",
            re.IGNORECASE,
        )
        for match in pattern.finditer(clause):
            claimed = next(s for s in _SHAPES if match.group(s))
            listed = str(self.product(product_id).get("specifications", {}).get("shape", "")).lower()
            self.use(offset + match.start(), offset + match.end())
            if not listed:
                self.add("shape", INSUFFICIENT, [product_id], "shape", claimed, code="not_in_catalog")
                continue
            right = (listed == claimed) != bool(match["neg"])
            self.add("shape", SUPPORTED if right else CONTRADICTED, [product_id], "shape", claimed,
                     self.fact(product_id, "shape"), "" if right else "wrong_shape")

    def check_category(self, clause: str, offset: int, mention: Mention) -> None:
        rest = clause[mention.end - offset:]
        match = re.match(r"\s*(?:is|are)\s+(?:an?\s+)((?:[\w-]+\s+){0,2}?)(paddle|shoe|ball)s?\b(?!\s+\w*hopper)", rest, re.IGNORECASE)
        if not match:
            return
        claimed = {"paddle": "paddles", "shoe": "shoes", "ball": "balls"}[match[2].lower()]
        product = self.product(mention.product_id)
        right = product.get("category") == claimed
        self.use(mention.end, mention.end + match.end())
        self.add("category", SUPPORTED if right else CONTRADICTED, [mention.product_id], "category", claimed,
                 f"{product['name']}: category {product.get('category')}", "" if right else "wrong_category")

    # --- comparisons and superlatives ------------------------------------

    def check_comparison(self, sentence: str, offset: int, first: Mention, second: Mention) -> bool:
        word = _COMPARATIVE.search(sentence)
        if not word or _NEGATION.search(sentence):
            return False
        position = offset + word.start()
        between = self.text[first.end:second.start]
        if first.end <= position < second.start:
            subject, other = first, second
        elif position >= second.end and re.search(r"compared\s+(?:with|to)\s*(?:the\s+)?$", self.text[offset:first.start], re.IGNORECASE):
            subject, other = second, first
        else:
            return False
        if not re.search(r"\b(?:than|compared|of the two)\b", between + sentence[word.end():], re.IGNORECASE):
            return False
        key = word.lastgroup
        attribute, direction = key.rsplit("_", 1)
        a, b = numeric_range(self.product(subject.product_id), attribute), numeric_range(self.product(other.product_id), attribute)
        ids = [subject.product_id, other.product_id]
        evidence = f"{self.fact(ids[0], attribute)}; {self.fact(ids[1], attribute)}"
        self.use(position, offset + word.end())
        if a is None or b is None:
            self.add("comparison", INSUFFICIENT, ids, attribute, direction, code="not_in_catalog")
            return True
        sign = 1 if direction == "min" else -1
        low_a, high_a = sorted((sign * a[0], sign * a[1]))
        low_b, high_b = sorted((sign * b[0], sign * b[1]))
        if high_a < low_b:
            status, code = SUPPORTED, ""
        elif low_a >= high_b:
            status, code = CONTRADICTED, "wrong_comparison"
        else:
            status, code = INSUFFICIENT, "overlapping_ranges"
        self.add("comparison", status, ids, attribute, direction, evidence, code)
        gap = re.search(rf"\$\s?({_NUMBER})\s+(?:more|less|cheaper|pricier)", sentence, re.IGNORECASE)
        if gap and attribute == "price":
            right = abs(_number(gap[1]) - abs(a[0] - b[0])) < 0.005
            self.use(offset + gap.start(), offset + gap.end())
            self.add("comparison", SUPPORTED if right else CONTRADICTED, ids, "price", "difference",
                     f"{evidence}; difference {format_price(abs(a[0] - b[0]))}", "" if right else "wrong_difference")
        return True

    def check_superlative(self, sentence: str, offset: int, mentions: list[Mention]) -> bool:
        beats = _NOTHING_BEATS.search(sentence)
        word = beats or _SUPERLATIVE.search(sentence)
        if not word or len(mentions) != 1:
            return False
        if not beats and (_NEGATION.search(sentence) or re.search(r"\b(?:some of|one of|second|third|next|among the)\b", sentence, re.IGNORECASE)):
            return False
        attribute, direction = word.lastgroup.rsplit("_", 1)
        product_id = mentions[0].product_id
        category, shape = self.scope_of(sentence, offset)
        claimed = f"{direction} {attribute}"
        self.use(offset + word.start(), offset + word.end())
        if beats:
            self.use(offset + beats.start(), offset + beats.end())
        # A restriction the checker does not model ("for beginners") makes the ranking unknowable.
        if category is None or re.search(r"\b(?:for|under|below|over|above|with|without|made)\b", sentence, re.IGNORECASE):
            self.add("superlative", INSUFFICIENT, [product_id], attribute, claimed, code="unsupported_scope")
            return True
        product = self.product(product_id)
        brand = self.brand_in(sentence, offset)
        # The words between the superlative and the noun it ranks.
        noun = next((m for m in _NOUN.finditer(sentence, word.end())
                     if not any(x.start <= offset + m.start() < x.end for x in self.mentions)), None)
        if noun and self.unmodelled(sentence[word.end():noun.start()], offset + word.end(), brand):
            self.add("superlative", INSUFFICIENT, [product_id], attribute, claimed, code="unsupported_scope")
            return True
        pool = self.in_scope(category, shape, brand)
        if product_id in self.borderline(category):
            self.add("superlative", INSUFFICIENT, [product_id], attribute, claimed, code="borderline_category")
            return True
        label = " ".join(filter(None, [brand, shape, category]))
        found = (category, shape, brand)
        sign = 1 if direction == "min" else -1
        ranges = {p["product_id"]: tuple(sorted((sign * r[0], sign * r[1])))
                  for p in pool if (r := numeric_range(p, attribute))}
        best = min(ranges, key=lambda i: ranges[i], default=None)
        truth = (f"{'Lowest' if direction == 'min' else 'Highest'} {attribute} among {label}: "
                 f"{self.fact(best, attribute)}") if best else ""
        if product_id not in {p["product_id"] for p in pool}:
            self.add("superlative", CONTRADICTED, [product_id], attribute, claimed,
                     f"{product['name']} is not in {label}. {truth}".strip(), "outside_scope", scope=found)
        elif product_id not in ranges:
            self.add("superlative", INSUFFICIENT, [product_id], attribute, claimed, code="not_in_catalog")
        elif any(high < ranges[product_id][0] for i, (_, high) in ranges.items() if i != product_id):
            self.add("superlative", CONTRADICTED, [product_id], attribute, claimed, truth, "wrong_ranking", scope=found)
        elif all(low >= ranges[product_id][1] for i, (low, _) in ranges.items() if i != product_id):
            self.add("superlative", SUPPORTED, [product_id], attribute, claimed, truth)
        else:
            self.add("superlative", INSUFFICIENT, [product_id], attribute, claimed, code="overlapping_ranges")
        return True

    # --- thresholds: single products, denials, counts and lists ----------

    def parse_bound(self, sentence: str):
        """``(attribute, test(range) -> yes/partly/no, label, span, limit)`` or None.

        ``limit`` is ``(attribute, below/above/between, low, high)``, as the planner words it.
        """
        between = _BETWEEN.search(sentence)
        match = between or _BOUND.search(sentence)
        if not match:
            return None
        unit = (match["unit"] or "").lower()
        op = "between" if between else match["op"].lower()
        if unit.startswith(("oz", "ounce", "lb")) or op in ("lighter than", "heavier than"):
            attribute = "weight"
        elif match["money"] or unit.startswith(("dollar", "usd")) or op in ("cheaper than", "pricier than"):
            attribute = "price"
        else:
            return None
        factor = 16.0 if unit.startswith("lb") else 1.0
        if between:
            low, high = _number(match["low"]) * factor, _number(match["high"]) * factor
            limit = (attribute, "between", low, high)
            full = lambda r: low <= r[0] and r[1] <= high
            some = lambda r: r[1] >= low and r[0] <= high
        else:
            value = _number(match["value"]) * factor
            inclusive = op in ("at most", "up to", "no more than", "at least")
            below = op in ("under", "below", "less than", "cheaper than", "lighter than", "at most", "up to", "no more than")
            limit = (attribute, "below" if below else "above", value, value)
            if below:
                full = lambda r: r[1] <= value if inclusive else r[1] < value
                some = lambda r: r[0] <= value if inclusive else r[0] < value
            else:
                full = lambda r: r[0] >= value if inclusive else r[0] > value
                some = lambda r: r[1] >= value if inclusive else r[1] > value

        def test(bounds):
            return "no" if bounds is None or not some(bounds) else "yes" if full(bounds) else "partly"

        return attribute, test, match.group(), match.span(), limit

    def check_bound(self, sentence: str, offset: int, listed: list[Mention]) -> bool:
        parsed = self.parse_bound(sentence)
        if not parsed:
            return False
        attribute, test, label, (start, end), limit = parsed
        category, shape = self.scope_of(sentence, offset)
        here = self.mentions_in(offset, offset + len(sentence))
        denial = re.search(
            r"\b(?:no|none of (?:our|the)|nothing|not any|(?:don't|do not|doesn't|does not) (?:have|carry|stock|sell|list)"
            r"[\w\s]{0,30}?\bany|there (?:are|is) no|aren't any|isn't any)\b", sentence, re.IGNORECASE)
        only = re.search(r"\bonly\b", sentence, re.IGNORECASE)

        # "The Monarch costs less than $150": a claim about the product itself.
        if category is None or (len(here) == 1 and not denial and not only and not listed):
            if len(here) == 1 and not denial and not only and not _NEGATION.search(sentence):
                product_id = here[0].product_id
                verdict = test(numeric_range(self.product(product_id), attribute))
                status = {"yes": SUPPORTED, "partly": INSUFFICIENT, "no": CONTRADICTED}[verdict]
                if numeric_range(self.product(product_id), attribute) is None:
                    status = INSUFFICIENT
                self.use(offset + start, offset + end)
                self.add("attribute", status, [product_id], attribute, label, self.fact(product_id, attribute),
                         "threshold" if status == CONTRADICTED else "")
                return True
            return False

        brand = self.brand_in(sentence, offset)
        pool = self.in_scope(category, shape, brand)
        self.scopes.add(category)
        verdicts = {p["product_id"]: test(numeric_range(p, attribute)) for p in pool}
        for product_id in self.borderline(category):  # may be listed, need not be
            if test(numeric_range(self.product(product_id), attribute)) != "no":
                verdicts[product_id] = "partly"
        full = [i for i, v in verdicts.items() if v == "yes"]
        partly = [i for i, v in verdicts.items() if v == "partly"]
        scope = " ".join(filter(None, [brand, shape, category]))
        names = ", ".join(self.fact(i, attribute) for i in full) or "none"
        truth = f"{scope.capitalize()} {label}: {names}"
        if partly:  # a listed range crosses the limit, or the category is arguable
            truth += f"; may also qualify: {', '.join(self.fact(i, attribute) for i in partly)}"
        found = (category, shape, brand, *limit)
        self.use(offset + start, offset + end)

        if denial and not only:
            self.use(offset + denial.start(), offset + denial.end())
            status = CONTRADICTED if full else INSUFFICIENT if partly else SUPPORTED
            self.add("denial", status, full, attribute, f"no {scope} {label}", truth,
                     "false_denial" if full else "", found)
            return True
        if _NEGATION.search(sentence):
            return False

        items = list(dict.fromkeys(m.product_id for m in [*here, *listed]))
        wrong = [i for i in items if i not in verdicts or verdicts[i] == "no"]
        for product_id in wrong:
            self.add("listing", CONTRADICTED, [product_id], attribute, f"{scope} {label}",
                     f"{self.fact(product_id, attribute)} ({self.product(product_id).get('category')})",
                     "listed_does_not_qualify")
        count = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?=[\w\s-]{0,30}?\b(?:paddles?|shoes?|balls?|bags?|accessor)\w*)", sentence[:start], re.IGNORECASE)
        if count:
            words = "one two three four five six seven eight nine ten".split()
            n = int(count[1]) if count[1].isdigit() else words.index(count[1].lower()) + 1
            self.use(offset + count.start(), offset + count.end())
            right = len(full) <= n <= len(full) + len(partly)
            self.add("count", SUPPORTED if right else CONTRADICTED, full, attribute, f"{n} {scope} {label}",
                     truth, "" if right else "wrong_count", found)
        complete = (bool(only) or bool(items) and bool(_COMPLETE_LEAD.search(sentence))
                    and not _PARTIAL_LEAD.search(sentence))
        if only:
            self.use(offset + only.start(), offset + only.end())
        said = {m.product_id for m in self.mentions}
        missing = [i for i in full if i not in items and i not in said]
        if complete and items and missing:
            self.add("listing", CONTRADICTED, missing, attribute, f"all {scope} {label}", truth,
                     "omitted_match", found)
        elif items and not wrong:
            status = SUPPORTED if all(verdicts[i] == "yes" for i in items) else INSUFFICIENT
            self.add("listing", status, items, attribute, f"{scope} {label}", truth, scope=found)
        return True

    def list_after(self, line_end: int) -> list[Mention]:
        """Products named by the bullet or numbered lines that follow a lead line."""
        found, position = [], line_end
        for line in self.text[line_end:].split("\n"):
            start, position = position, position + len(line) + 1
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"(?:[-*•]|\d+\.)\s", stripped):
                here = self.mentions_in(start, start + len(line))
                if here and not line.startswith(("   ", "\t")):
                    found.append(here[0])
                continue
            if found and re.match(r"(?:price|weight|shape|core|face|length|width|grip)\b", stripped, re.IGNORECASE):
                continue
            break
        return found

    # --- commitments -----------------------------------------------------

    def check_commitments(self, sentence: str, products: list[str]) -> None:
        match = _COMMITMENT.search(sentence)
        if (not match or not _PROMISES.search(sentence) or _NOT_A_PROMISE.search(sentence)
                or sentence.rstrip().endswith("?")):
            return
        term = match["term"].lower().split()[0][:6]
        records = [self.product(i) for i in products] or self.catalog.values()
        if any(term in str(record).lower() for record in records):
            return
        self.add("commitment", INSUFFICIENT, products, "", "commercial promise", code="unsupported_commitment")

    # --- driver ----------------------------------------------------------

    def run(self) -> Report:
        for mention in self.mentions:
            self.use(mention.start, mention.end)
        for phrase in _PHRASES.finditer(self.text):
            self.use(*phrase.span())
        current: str | None = None  # the product an indented or "It ..." line refers to
        columns: list[str] = []
        position = 0
        for line in self.text.split("\n"):
            start, position = position, position + len(line) + 1
            if not line.strip():
                continue
            if line.strip().startswith("|"):
                columns = self.table_row(line, start, columns)
                continue
            here = self.mentions_in(start, start + len(line))
            bare = line
            for m in reversed(here):
                bare = bare[:m.start - start] + bare[m.end - start:]
            if len(here) == 1 and not re.sub(r"[\W\d_]+", "", bare):
                current = here[0].product_id  # a heading such as "1. Selkirk AMPED S2:"
                continue
            attribute_line = re.match(r"\s*(?:[-*•]\s*)?(?:price|weight|shape|length|width|grip size|handle length|capacity|compartments|holes?)\s*:", line, re.IGNORECASE)
            if not attribute_line and not here and not re.match(r"\s*(?:it|its|this)\b", line, re.IGNORECASE):
                current = None
            for match in re.finditer(r".+?(?:[.!?](?=\s|$)|$)", line):
                current = self.sentence(match.group(), start + match.start(), position - 1, current)
        return Report(tuple(self.claims), self.covered())

    def sentence(self, sentence: str, offset: int, line_end: int, current: str | None) -> str | None:
        here = self.mentions_in(offset, offset + len(sentence))
        ids = list(dict.fromkeys(m.product_id for m in here))
        self.check_commitments(sentence, ids or ([current] if current else []))
        listed = self.list_after(line_end) if sentence.rstrip().endswith(":") else []
        # "weight" rules must not be applied to swing or twist weight.
        other_weight = bool(re.search(r"\b(?:swing|twist)[ -]?weight", sentence, re.IGNORECASE))
        superlative = not other_weight and self.check_superlative(sentence, offset, here)
        bounded = not (superlative or other_weight) and self.check_bound(sentence, offset, listed)
        if len(ids) == 2 and not (bounded or other_weight):
            self.check_comparison(sentence, offset, here[0], here[-1])
        split = None
        if len(ids) == 1:
            if (current and current != ids[0] and re.match(r"\W*(?:it|its|they|this)\b", sentence, re.IGNORECASE)
                    and re.search(r"\b(?:compared|than|versus|vs|while|whereas)\b", sentence, re.IGNORECASE)):
                split = here[0].start - offset
                self.check_values(sentence[:split], offset, current)
                self.check_values(sentence[split:], offset + split, ids[0])
            current = ids[0]
            self.check_category(sentence, offset, here[0])
        if split is not None:
            pass
        elif len(ids) <= 1:
            if current and not (bounded and not ids):
                for clause in re.finditer(r"[^;]+", sentence):
                    self.check_values(clause.group(), offset + clause.start(), current)
                    self.check_shape(clause.group(), offset + clause.start(), current)
        else:
            # Several products: only a value written straight after a name is its own.
            for mention in here:
                after = re.match(r"\s*(?:\(|,?\s*at\s+)[^),;]*\)?", self.text[mention.end:offset + len(sentence)])
                if after:
                    self.check_values(after.group(), mention.end, mention.product_id)
        return current

    def table_row(self, line: str, start: int, columns: list[str]) -> list[str]:
        cells = [(m.group(1).strip(), start + m.start(1)) for m in re.finditer(r"\|([^|]*)(?=\|)", line)]
        if all(set(text) <= set("-: ") for text, _ in cells):
            return columns
        here = self.mentions_in(start, start + len(line))
        if not here:
            self.use(start, start + len(line))
            return [text.lower() for text, _ in cells]
        product_id = here[0].product_id
        for column, (text, offset) in zip(columns, cells):
            if column in ("price", "weight", "length", "width", "shape"):
                lead = f"{column}: "
                if column == "shape":
                    self.check_shape(lead + text, offset - len(lead), product_id)
                else:
                    self.check_values(lead + text, offset - len(lead), product_id)
        return columns

    def covered(self) -> bool:
        categories = {self.product(m.product_id).get("category") for m in self.mentions}
        for match in TOKEN.finditer(self.text):
            if any(start < match.end() and match.start() < end for start, end in self.used):
                continue
            word = normalise(match.group())
            if word in _FILLER:
                continue
            noun = _NOUN.fullmatch(word)
            # A category word is harmless only if it matches every product named.
            if noun and (categories == {noun.lastgroup} or not categories and noun.lastgroup in self.scopes):
                continue
            shape = _SHAPE.fullmatch(word)
            if shape and any(c.kind == "superlative" and c.status == SUPPORTED for c in self.claims):
                continue
            return False
        return True


def verify(answer: str, catalog: Catalog | None = None) -> Report:
    """Check ``answer`` against the current catalog."""
    return _Checker(answer, catalog or load_catalog()).run()
