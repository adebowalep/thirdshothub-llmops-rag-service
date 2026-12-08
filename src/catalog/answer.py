"""Execute a plan against the catalog and phrase the result. No model involved.

Every product and value in the text comes from a catalog record, so an answer
built here cannot name a product that does not exist or alter a specification.
"""

from dataclasses import dataclass

from src.catalog.attributes import LABELS, numeric_range, value_of
from src.catalog.planner import Filter, Plan
from src.catalog.store import Catalog

_MAX_LISTED = 25
_MAX_EVIDENCE_ROWS = 100


@dataclass(frozen=True)
class CatalogAnswer:
    text: str
    product_ids: tuple[str, ...]
    # What a ranking was computed from, for answers whose own products cannot show it.
    evidence_title: str = ""
    evidence: str = ""


def scope(plan: Plan, catalog: Catalog) -> list[dict]:
    """Products matching the plan's category and brand (not its filters)."""
    return [
        p for p in catalog.values()
        if (not plan.categories or p.get("category") in plan.categories)
        and (not plan.brands or p.get("brand") in plan.brands)
    ]


def _matches(product: dict, rule: Filter) -> str:
    """"yes", "partly" (a weight range straddles the limit) or "no"."""
    if rule.op in ("contains", "excludes"):
        specs = product.get("specifications", {})
        text = " ".join(str(specs.get(k, "")) for k in rule.keys).lower()
        found = rule.term in text.replace("fibre", "fiber")
        if rule.op == "contains":
            return "yes" if found else "no"
        # An unlisted value cannot prove the product lacks the term.
        return "no" if found else "yes" if text.strip() else "partly"
    bounds = numeric_range(product, rule.attribute)
    if bounds is None:
        return "no"
    low, high = bounds
    if rule.op == "below":
        full, some = high < rule.high, low < rule.high
    elif rule.op == "above":
        full, some = low > rule.low, high > rule.low
    else:
        full, some = rule.low <= low and high <= rule.high, high >= rule.low and low <= rule.high
    return "yes" if full else "partly" if some else "no"


def apply_filters(products: list[dict], filters: tuple[Filter, ...]) -> tuple[list[dict], list[dict]]:
    matched, partial = [], []
    for product in products:
        results = [_matches(product, rule) for rule in filters]
        if "no" in results:
            continue
        (partial if "partly" in results else matched).append(product)
    return matched, partial


def _shown_attributes(plan: Plan) -> list[str]:
    shown = ["price"]
    for rule in plan.filters:
        shown.append(rule.keys[0] if rule.keys else rule.attribute)
    if plan.superlative:
        shown.append(plan.superlative[0])
    if plan.comparison:
        shown.append(plan.comparison[0])
    shown.extend(plan.attributes)
    return list(dict.fromkeys(shown))


def _line(product: dict, attributes: list[str]) -> str:
    parts = []
    for attribute in attributes:
        value = value_of(product, attribute)
        parts.append(f"{LABELS[attribute].lower()} {value or 'not listed'}")
    return f"- {product['name']}: " + ", ".join(parts)


# (singular, plural) used to name what a question asked about.
_NOUNS = {
    "paddles": ("paddle", "paddles"), "balls": ("ball product", "ball products"),
    "bags": ("bag", "bags"), "apparel": ("apparel item", "apparel items"),
    "shoes": ("shoe model", "shoe models"), "accessories": ("accessory", "accessories"),
}


def _a(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word


def _clause(rule: Filter) -> str:
    if rule.op in ("contains", "excludes"):
        label = LABELS[rule.attribute].lower()
        if rule.op == "excludes":
            return f"whose listed {label} does not mention {rule.term}"
        if rule.attribute == "indoor_outdoor":
            return f"for {rule.term} play"
        return f"with {_a(rule.term)} {'face' if rule.attribute == 'face_material' else label}"
    unit = (lambda n: f"${n:g}") if rule.attribute == "price" else (lambda n: f"{n:g} oz")
    verb = "priced" if rule.attribute == "price" else "weighing"
    if rule.op == "between":
        return f"{verb} from {unit(rule.low)} to {unit(rule.high)}"
    return f"{verb} {'under' if rule.op == 'below' else 'over'} {unit(rule.low)}"


def _describe(plan: Plan, count: int = 0) -> str:
    """What the question asked for, e.g. "paddles priced under $100"."""
    form = 0 if count == 1 else 1
    noun = " and ".join(_NOUNS[c][form] for c in plan.categories) or ("product" if form == 0 else "products")
    if plan.brands:
        noun = f"{'/'.join(plan.brands)} {noun}"
    clauses = " and ".join(_clause(rule) for rule in plan.filters)
    return f"{noun} {clauses}" if clauses else noun


def _listing(plan: Plan, catalog: Catalog) -> CatalogAnswer:
    candidates = scope(plan, catalog)
    matched, partial = apply_filters(candidates, plan.filters)
    attributes = _shown_attributes(plan)
    by_price = lambda p: (p.get("price") or 0, p["name"])
    matched.sort(key=by_price)
    partial.sort(key=by_price)
    if not matched and not partial:
        return CatalogAnswer(f"I found no {_describe(plan)} in the catalog.", ())
    lines = []
    if matched:
        lines.append(f"We carry {len(matched)} {_describe(plan, len(matched))}:")
        lines += [_line(p, attributes) for p in matched[:_MAX_LISTED]]
        if len(matched) > _MAX_LISTED:
            lines.append(f"...and {len(matched) - _MAX_LISTED} more. Narrow the question to see them.")
    if partial:
        reason = (
            "the catalog does not list that detail"
            if any(rule.op == "excludes" for rule in plan.filters)
            else "their listed range crosses the limit"
        )
        lines.append(f"These may or may not qualify, because {reason}:")
        lines += [_line(p, attributes) for p in partial[:_MAX_LISTED]]
    ids = [p["product_id"] for p in (matched + partial)[:_MAX_LISTED]]
    return CatalogAnswer("\n".join(lines), tuple(ids))


def _comparison_table(plan: Plan, measured: list, attribute: str, direction: str) -> str:
    """The compared value of every candidate, best first.

    Best-first order means that if the table is cut short, no omitted row could
    have beaten the ones shown.
    """
    index, sign = (0, 1) if direction == "min" else (1, -1)
    ordered = sorted(
        measured,
        key=lambda row: (row[0] is None, sign * row[0][index] if row[0] else 0, row[1]["name"]),
    )
    order = "lowest" if direction == "min" else "highest"
    lines = [
        f"{LABELS[attribute]} of all {_describe(plan)} in the catalog "
        f"({len(ordered)}), {order} first:"
    ]
    lines += [_line(product, [attribute]) for _, product in ordered[:_MAX_EVIDENCE_ROWS]]
    if len(ordered) > _MAX_EVIDENCE_ROWS:
        lines.append(f"{len(ordered) - _MAX_EVIDENCE_ROWS} further rows omitted; none ranks higher.")
    return "\n".join(lines)


def _superlative(plan: Plan, catalog: Catalog) -> CatalogAnswer:
    attribute, direction = plan.superlative
    matched, partial = apply_filters(scope(plan, catalog), plan.filters)
    measured = [(numeric_range(p, attribute), p) for p in matched + partial]
    known = [(bounds, p) for bounds, p in measured if bounds is not None]
    if not known:
        return CatalogAnswer(
            f"The catalog does not list {LABELS[attribute].lower()} for any {_describe(plan)}.", ()
        )
    pick = min if direction == "min" else max
    index = 0 if direction == "min" else 1
    best = pick(bounds[index] for bounds, _ in known)
    winners = [p for bounds, p in known if bounds[index] == best]
    low_high = {p["product_id"]: bounds for bounds, p in known}
    # A range can overlap the winner's value: say so instead of implying certainty.
    edge = max(low_high[w["product_id"]][1] for w in winners) if direction == "min" else min(
        low_high[w["product_id"]][0] for w in winners
    )
    overlapping = [
        p for bounds, p in known
        if p not in winners and (bounds[0] <= edge if direction == "min" else bounds[1] >= edge)
    ]
    word = {"min": "lowest", "max": "highest"}[direction]
    attributes = _shown_attributes(plan)
    head = f"{word.capitalize()} {LABELS[attribute].lower()} among {_describe(plan)}"
    head += f" ({len(winners)} tied):" if len(winners) > 1 else ":"
    lines = [head] + [_line(p, attributes) for p in winners]
    if overlapping:
        lines.append("Listed ranges overlap with:")
        lines += [_line(p, attributes) for p in overlapping]
    unlisted = len(measured) - len(known)
    if unlisted:
        lines.append(f"{unlisted} products do not list this attribute and were not compared.")
    return CatalogAnswer(
        "\n".join(lines),
        tuple(p["product_id"] for p in winners + overlapping),
        evidence_title=_describe(plan),
        evidence=_comparison_table(plan, measured, attribute, direction),
    )


def _comparison(plan: Plan, catalog: Catalog) -> CatalogAnswer:
    products = [catalog.products[i] for i in plan.named]
    attributes = list(dict.fromkeys(
        ([plan.comparison[0]] if plan.comparison else []) + list(plan.attributes)
    )) or ["price"]
    lines = [_line(p, attributes) for p in products]
    if plan.comparison:
        attribute, direction = plan.comparison
        ranges = [numeric_range(p, attribute) for p in products]
        label = LABELS[attribute].lower()
        if any(r is None for r in ranges):
            verdict = f"The catalog does not list {label} for all of them, so I cannot rank them."
        else:
            ordered = sorted(zip(ranges, products), key=lambda pair: pair[0], reverse=direction == "max")
            (first_range, first), (second_range, _) = ordered[0], ordered[1]
            overlap = (
                first_range[1] >= second_range[0] if direction == "min"
                else first_range[0] <= second_range[1]
            )
            if overlap:
                verdict = f"Their listed {label} is equal or overlapping, so neither is clearly ahead."
            else:
                word = "lower" if direction == "min" else "higher"
                verdict = f"{first['name']} has the {word} {label}."
                if attribute == "price" and len(products) == 2:
                    gap = abs(first_range[0] - second_range[0])
                    verdict = f"{first['name']} has the {word} price, by ${gap:,.2f}."
        lines.insert(0, verdict)
    return CatalogAnswer("\n".join(lines), plan.named)


def answer_from_catalog(plan: Plan, catalog: Catalog) -> CatalogAnswer | None:
    """An exact answer, or None when the question needs the model."""
    kind = plan.kind
    if kind == "invalid":
        return CatalogAnswer(plan.invalid, ())
    if kind == "list":
        return _listing(plan, catalog)
    if kind == "superlative":
        return _superlative(plan, catalog)
    if kind == "compare":
        return _comparison(plan, catalog)
    return None
