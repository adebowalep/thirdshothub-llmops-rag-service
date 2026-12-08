"""Which catalog facts to show with a withheld answer.

A fact that disproves a sentence is not always an answer to the customer: an
answer can reverse the question's limit, or wander to another product. A fact
is shown only if it is about what was asked. Otherwise the answer is simply
withheld.
"""

from src.catalog.planner import Plan, plan_query
from src.catalog.store import Catalog
from src.verification.claims import CONTRADICTED, Claim, Report

# Words in a question that ask for nothing more. Any other word the planner does
# not understand ("waterproof", "beginner") may restrict the answer.
_HARMLESS = frozenset(
    """looking options option could would can if whether tell know curious wondering walk through
    please hi hello thanks find want like available there weighing weighs weigh priced costing
    heavier lighter pricier cheaper i'm im just also check currently stock stocked sell""".split()
)
_SET_KINDS = ("listing", "denial", "count")


def _answers(claim: Claim, plan: Plan) -> bool:
    """True if the catalog fact behind ``claim`` addresses the question."""
    if claim.kind in _SET_KINDS or claim.kind == "superlative":
        if not claim.scope or plan.negated or plan.named or set(plan.unknown) - _HARMLESS:
            return False
        category, shape, brand = claim.scope[:3]
        shapes = {f.term for f in plan.filters if f.keys == ("shape",)}
        numeric = [(f.attribute, f.op, f.low, f.high) for f in plan.filters if not f.keys]
        if (list(plan.categories) != [category] or shapes != ({shape} if shape else set())
                or list(plan.brands) != ([brand] if brand else [])
                or len(plan.filters) != len(numeric) + len(shapes)):
            return False
        if claim.kind == "superlative":
            direction, attribute = claim.claimed.split(" ", 1)
            return plan.superlative == (attribute, direction) and not numeric
        return numeric == [claim.scope[3:]]
    # A statement about named products: the question has to be about one of them.
    return bool(set(claim.product_ids) & set(plan.named))


def corrections_for(report: Report, question: str, catalog: Catalog, limit: int = 4) -> str:
    """Catalog facts that answer ``question``, or "" to withhold without any."""
    plan = plan_query(question, catalog)
    facts = dict.fromkeys(
        c.evidence for c in report.with_status(CONTRADICTED) if c.evidence and _answers(c, plan)
    )
    if not facts:
        return ""
    return "\n\nFrom the catalog:\n" + "\n".join(f"- {fact}" for fact in list(facts)[:limit])
