"""The integration scenarios, shared by the pytest suite and the live runner.

Each step sends one request. For fault injection, ``answer`` is what the stand-in
model "generates". Answers are built from the catalog when the scenario is run,
so a price change does not leave them stale.

An engine passed to ``run_scenario`` provides:

    send(step, answer) -> observed   (see ``problems`` for the fields)
    change_price(product_id, price)  update the running service's catalog
"""

from dataclasses import dataclass, field

from src.catalog.attributes import format_price, numeric_range
from src.catalog.store import Catalog

# The service's own wording (src/guardrails/wrapper.py); a test keeps them equal.
WITHHELD = (
    "I'm not confident in an answer based on the available product information. "
    "Please rephrase or contact support."
)
VANGUARD, HYPERION, AMPED, BANTAM = "prod_007", "prod_002", "prod_001", "prod_006"


@dataclass
class Step:
    question: str = ""
    answer: str = ""  # injected text
    expect: dict = field(default_factory=dict)
    endpoint: str = "/query"
    new_price: tuple = ()  # (product_id, price): a catalog update instead of a request


@dataclass
class Scenario:
    id: str
    group: str
    steps: list
    strict_stream: bool = False


def _paddles(catalog: Catalog) -> list[dict]:
    return [p for p in catalog.values() if p["category"] == "paddles"]


def build(catalog: Catalog) -> list[Scenario]:
    p = catalog.products
    name = lambda i: p[i]["name"]
    weight = lambda i: numeric_range(p[i], "weight")[0]
    price = lambda i: format_price(p[i]["price"])
    heaviest = max(_paddles(catalog), key=lambda x: numeric_range(x, "weight")[1])
    top_weight = numeric_range(heaviest, "weight")[1]
    dearest = max(_paddles(catalog), key=lambda x: x["price"])
    elongated = p[HYPERION]
    assert elongated["specifications"]["shape"] == "elongated"
    assert weight(HYPERION) < weight(VANGUARD) and dearest["price"] > 185

    verified = {"decision": "verified", "judged": False, "blocked": None, "served": True}
    deferred = {"decision": "defer", "judged": True, "blocked": None, "served": True}

    def withheld(code: str, correction) -> dict:
        return {"decision": "contradicted", "judged": False, "served": False,
                "blocked": f"catalog_contradiction: {code}", "correction": correction}

    price_claim = f"The {name(AMPED)} costs {price(AMPED)}."
    repeat_question = f"Remind my cousin what the {name(AMPED)} will set them back."

    return [
        Scenario("correct-values", "correct", [Step(
            f"Talk my cousin through what the {name(VANGUARD)} weighs and costs.",
            f"The {name(VANGUARD)} weighs {weight(VANGUARD):g} oz and costs {price(VANGUARD)}.",
            verified)]),
        Scenario("correct-comparison", "correct", [Step(
            f"Between the {name(HYPERION)} and the {name(VANGUARD)}, which is kinder to carry?",
            f"The {name(HYPERION)} is lighter than the {name(VANGUARD)}.", verified)]),
        Scenario("correct-superlative", "correct", [Step(
            "I wonder which of your paddles sits at the very top of the price ladder.",
            f"The {dearest['name']} is the most expensive paddle we stock.", verified)]),

        Scenario("false-weight-denial", "incorrect", [Step(
            f"Walk me through whether any paddle weighs more than {top_weight - 0.05:g} oz.",
            f"There are no paddles heavier than {top_weight - 0.05:g} oz.",
            withheld("false_denial", heaviest["name"]))]),
        Scenario("wrong-shape", "incorrect", [Step(
            f"Remind me about the outline of the {name(HYPERION)}.",
            f"The {name(HYPERION)} is a widebody paddle.",
            withheld("wrong_shape", "shape elongated"))]),
        Scenario("false-price-denial", "incorrect", [Step(
            "Could you check whether paddles above $185 are available?",
            "No paddles cost more than $185.", withheld("false_denial", dearest["name"]))]),
        Scenario("correction-not-asked-for", "correction", [Step(
            "Could you check whether paddles over $160 are available?",
            f"Here are the paddles available for under $160:\n- {name(BANTAM)}",
            withheld("omitted_match", False))]),

        Scenario("descriptive-feel", "descriptive", [Step(
            f"How does the {name(AMPED)} feel up at the net?",
            f"The {name(AMPED)} feels forgiving up at the net.", deferred)]),
        Scenario("descriptive-beginner", "descriptive", [Step(
            "Which paddle might be more comfortable for a beginner?",
            f"A beginner may find the {name(BANTAM)} comfortable.", deferred)]),
        Scenario("descriptive-preference", "descriptive", [Step(
            "I love hitting hard. What would you lean towards?",
            f"If power matters most to you, I would lean towards the {name(VANGUARD)}.", deferred)]),

        Scenario("exact-catalog-query", "exact", [Step(
            "Which paddles cost less than $150?",
            expect={"path": "catalog", "decision": None, "judged": False, "blocked": None,
                    "served": True,
                    "contains": [x["name"] for x in _paddles(catalog) if x["price"] < 150]})]),

        Scenario("cache-and-catalog-update", "cache", [
            Step(repeat_question, price_claim, verified | {"cached": False}),
            Step(repeat_question, price_claim,
                 {"decision": None, "judged": False, "blocked": None, "served": True,
                  "cached": True, "generated": False}),
            Step("Tell my uncle the weight of the " + name(BANTAM) + " once more.",
                 f"The {name(BANTAM)} weighs {weight(BANTAM) + 2:g} oz.",
                 withheld("wrong_value", False) | {"correction": name(BANTAM), "cached": False}),
            Step("Tell my uncle the weight of the " + name(BANTAM) + " once more.",
                 f"The {name(BANTAM)} weighs {weight(BANTAM):g} oz.",
                 verified | {"cached": False, "generated": True}),
            Step(new_price=(AMPED, round(p[AMPED]["price"] + 10, 2))),
            # The cached answer now quotes the old price, so it must not be served.
            Step(repeat_question, price_claim,
                 withheld("wrong_value", format_price(p[AMPED]["price"] + 10))
                 | {"cached": False, "generated": True}),
        ]),

        Scenario("interactive-stream-rejected", "streaming", [Step(
            "Walk me through whether any paddle costs more than $185.",
            "No paddles cost more than $185.",
            {"decision": "contradicted", "judged": False, "served": False,
             "blocked": "catalog_contradiction", "released": "all"},
            endpoint="/query/stream")]),
        Scenario("strict-stream-rejected", "streaming", [Step(
            "Walk me through whether any paddle costs more than $185.",
            "No paddles cost more than $185.",
            withheld("false_denial", dearest["name"]) | {"released": "none"},
            endpoint="/query/stream")], strict_stream=True),
        Scenario("strict-stream-correct", "streaming", [Step(
            f"Talk my neighbour through what the {name(HYPERION)} weighs and costs.",
            f"The {name(HYPERION)} weighs {weight(HYPERION):g} oz and costs {price(HYPERION)}.",
            verified | {"released": "all"}, endpoint="/query/stream")], strict_stream=True),
    ]


def problems(step: Step, seen: dict) -> list[str]:
    """Where an observed response differs from what the step expects.

    ``seen`` has: answer, blocked_by, cached, model, decision (fact-checker, or
    None if it did not run), judged, generated (was the model asked), tokens
    (text streamed before the final event, for streams).
    """
    expect, found = step.expect, []
    want = lambda label, ok, got: None if ok else found.append(f"{label}: got {got!r}")
    blocked = seen["blocked_by"] or ""
    if expect["blocked"] is None:
        want("not blocked", not blocked or blocked.startswith(("pii_redacted", "output_pii")), blocked)
    else:
        want("blocked_by", blocked.startswith(expect["blocked"]), seen["blocked_by"])
    want("fact-check decision", seen["decision"] == expect["decision"], seen["decision"])
    want("judge called", seen["judged"] == expect["judged"], seen["judged"])
    for key in ("cached", "generated"):
        if key in expect:
            want(key, seen[key] == expect[key], seen[key])
    path = expect.get("path")
    if path == "catalog":
        want("catalog route", seen["model"] == "catalog" and not seen["generated"], seen["model"])
    for text in expect.get("contains", []):
        want(f"answer names {text}", text in seen["answer"], seen["answer"])

    streamed = step.endpoint == "/query/stream"
    if expect["served"] and step.answer:
        want("answer served", seen["answer"].startswith(step.answer), seen["answer"])
    if not expect["served"] and not (streamed and expect.get("released") == "all"):
        want("rejected text absent", step.answer not in seen["answer"], seen["answer"])
        correction = expect.get("correction")
        if correction is False:
            want("no correction", seen["answer"] == WITHHELD, seen["answer"])
        elif correction:
            want("correction", correction in seen["answer"], seen["answer"])
    if expect.get("released") == "none":
        want("no tokens released", seen["tokens"] == "", seen["tokens"])
    elif expect.get("released") == "all":
        want("tokens released", seen["tokens"].startswith(step.answer), seen["tokens"])
    return found


def run_scenario(scenario: Scenario, engine) -> list[dict]:
    """One record per request: what was observed and what was wrong with it."""
    records = []
    for step in scenario.steps:
        if step.new_price:
            engine.change_price(*step.new_price)
            continue
        seen = engine.send(step, step.answer)
        records.append({"scenario": scenario.id, "group": scenario.group,
                        "endpoint": step.endpoint, "question": step.question,
                        "injected": step.answer, **seen, "problems": problems(step, seen)})
    return records
