"""Structured catalog queries: exact answers, and refusing to guess."""

import pytest

from src.catalog import answer_from_catalog, load_catalog, plan_query


def _answer(question):
    catalog = load_catalog()
    return answer_from_catalog(plan_query(question, catalog), catalog)


def _names(ids):
    catalog = load_catalog()
    return {catalog.products[i]["name"] for i in ids}


@pytest.mark.parametrize("question, expected", [
    ("What shoes do you carry?", {"prod_022", "prod_023", "prod_024"}),
    ("Which paddles cost less than $150?", {"prod_001", "prod_005", "prod_006", "prod_026"}),
    ("What paddles do you have between $150 and $180?",
     {"prod_003", "prod_004", "prod_028", "prod_030", "prod_031"}),
    ("Which paddles have a fiberglass face?",
     {"prod_001", "prod_003", "prod_006", "prod_026", "prod_029"}),
    ("What is the most expensive paddle you sell?", {"prod_007"}),
    ("Which is your lightest paddle?", {"prod_006"}),
    ("What is the cheapest product you sell?", {"prod_020"}),
    ("Which bag has the most compartments?", {"prod_014"}),
])
def test_exact_results(question, expected):
    assert set(_answer(question).product_ids) == expected


def test_every_listed_value_comes_from_the_catalog():
    catalog = load_catalog()
    result = _answer("Which paddles cost less than $150?")
    for product_id in result.product_ids:
        product = catalog.products[product_id]
        assert f"{product['name']}: price ${product['price']:.2f}" in result.text


def test_ties_are_reported_not_broken_arbitrarily():
    result = _answer("Which ball has the most holes?")
    assert len(result.product_ids) == 3 and "3 tied" in result.text


def test_weight_ranges_that_straddle_a_limit_are_flagged():
    result = _answer("Which paddles weigh less than 7.8 oz?")
    certain, _, uncertain = result.text.partition("may or may not qualify")
    assert "Paddletek Bantam" in certain and "Bread & Butter" in uncertain
    assert "Bread & Butter" not in certain


def test_comparison_is_computed_and_states_the_difference():
    result = _answer("How much more is the Selkirk Vanguard than the AMPED S2?")
    assert result.text.startswith("Selkirk Vanguard Power Air has the higher price, by $120.00.")
    result = _answer("Which is cheaper, the Engage Pursuit MX or the HEAD Radical Tour?")
    assert result.text.startswith("HEAD Radical Tour has the lower price, by $10.00.")


def test_ambiguous_brand_reference_lists_every_candidate():
    result = _answer("What is the price of the Selkirk paddles?")
    assert _names(result.product_ids) == {"Selkirk AMPED S2", "Selkirk Vanguard Power Air"}


def test_missing_attribute_is_stated():
    result = _answer("Which bags do you sell and what is their weight?")
    assert result.text.count("weight not listed") == 3


@pytest.mark.parametrize("question, words", [
    ("Show me paddles under $0.", "positive limit"),
    ("Which paddles are between $200 and $100?", "range"),
])
def test_invalid_filters_are_explained(question, words):
    result = _answer(question)
    assert words in result.text and result.product_ids == ()


def test_no_match_says_so():
    result = _answer("Which shoes are under $5?")
    assert "no " in result.text.lower() and result.product_ids == ()


@pytest.mark.parametrize("question", [
    "What is the cheapest waterproof bag?",          # unknown constraint
    "What is a good paddle for beginners?",          # advice
    "Which paddles aren't suited to beginners?",     # negation
    "Do you sell Nike court shoes?",                 # brand we do not carry
    "What is the weight of the Selkirk AMPED S2?",   # single lookup: model phrases it
    "Compare the Selkirk Vanguard and JOOLA Hyperion for a beginner.",
    "What is a hybrid paddle?",                      # definition, not a listing
    "Which paddles do you have in stock?",           # availability is not known
    "What is the cheapest paddle and ball?",         # one of each
    "Which are the two cheapest paddles?",
    "What is the average price of your paddles?",
])
def test_defers_to_the_model_instead_of_dropping_a_constraint(question):
    assert _answer(question) is None


@pytest.mark.parametrize("question, ids", [
    ("what does the chorus shapeshifter cost", ["prod_029"]),
    ("Franklin X-40 vs Franklin X-26", ["prod_008", "prod_011"]),
    ("Can this enhance my spin?", []),
    ("Is it rated 4.5 stars?", []),
    ("What is the difference between indoor and outdoor balls?", []),
])
def test_product_name_resolution(question, ids):
    assert list(plan_query(question, load_catalog()).named) == ids


@pytest.mark.parametrize(
    ("question", "attribute", "pick"),
    [
        ("What is the most expensive paddle you sell?", "price", max),
        ("What is the cheapest product you sell?", "price", min),
    ],
)
def test_superlative_sources_show_every_value_compared(question, attribute, pick):
    from src.gateway.router import catalog_response
    from src.guardrails.redaction import redact_response

    response = catalog_response(question)
    table = response.sources[-1]
    assert table.doc_id.startswith("catalog:")

    catalog = load_catalog()
    category = "paddles" if "paddle" in question else None
    candidates = [p for p in catalog.values() if category in (None, p["category"])]
    rows = table.chunk_text.splitlines()[1:]
    assert len(rows) == len(candidates)
    for product in candidates:
        assert f"- {product['name']}: {attribute} ${product[attribute]:,.2f}" in rows

    best = pick(candidates, key=lambda p: p[attribute])
    assert best["name"] in rows[0] and best["name"] in response.answer
    assert redact_response(response)[0].sources[-1].chunk_text == table.chunk_text


def test_a_shortened_table_keeps_the_best_rows(monkeypatch):
    from src.catalog import answer

    monkeypatch.setattr(answer, "_MAX_EVIDENCE_ROWS", 2)
    result = _answer("What is the most expensive paddle you sell?")
    assert "Selkirk Vanguard Power Air" in result.evidence.splitlines()[1]
    assert result.evidence.endswith("further rows omitted; none ranks higher.")


def test_only_superlatives_carry_a_comparison_table():
    assert _answer("Which paddles cost less than $150?").evidence == ""


def test_redaction_leaves_every_comparison_table_intact():
    import json
    from pathlib import Path

    from src.gateway.router import catalog_response
    from src.guardrails.redaction import redact_response

    questions = Path(__file__).resolve().parents[2] / "data/eval/v1/questions.jsonl"
    checked = 0
    for line in questions.read_text().splitlines():
        response = catalog_response(json.loads(line)["question"])
        if response and response.sources and response.sources[-1].doc_id.startswith("catalog:"):
            assert redact_response(response)[0].sources[-1] == response.sources[-1]
            checked += 1
    assert checked >= 15


def test_material_exclusion_is_answered_from_the_catalog():
    result = _answer("Which paddles aren't made with carbon fiber?")
    assert set(result.product_ids) == {"prod_001", "prod_003", "prod_005", "prod_006", "prod_031"}
    assert result.text.startswith(
        "We carry 5 paddles whose listed face material does not mention carbon:"
    )


@pytest.mark.parametrize("question", [
    "Which paddles aren't good for beginners?",
    "Which paddles without carbon are not for beginners?",
    "Which products are not made with carbon fiber?",
    "Which paddles don't have a 16 mm core?",
])
def test_other_negations_still_go_to_the_model(question):
    assert _answer(question) is None


def test_exclusion_and_inclusion_do_not_share_a_cache_signature():
    catalog = load_catalog()
    with_carbon = plan_query("Which paddles are made with carbon fiber?", catalog)
    without = plan_query("Which paddles are not made with carbon fiber?", catalog)
    assert with_carbon.signature() != without.signature()


@pytest.mark.parametrize("question, opening", [
    ("Show me paddles under $100.", "We carry 1 paddle priced under $100:"),
    ("Which paddles use a 16 mm core?", "We carry 4 paddles with a 16 mm core:"),
    ("Which paddles have an elongated shape?", "We carry 6 paddles with an elongated shape:"),
    ("What Selkirk products do you sell?", "We carry 3 Selkirk products:"),
])
def test_listings_open_with_a_plain_sentence(question, opening):
    assert _answer(question).text.startswith(opening)
