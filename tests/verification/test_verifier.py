"""The catalog fact-checker, on the committed products. No model calls."""

import copy
import json
from pathlib import Path

import pytest

from src.catalog.store import Catalog, read_directory
from src.verification import verify
from src.verification.claims import CONTRADICTED, INSUFFICIENT
from src.verification.corrections import corrections_for

REPO = Path(__file__).resolve().parents[2]
CATALOG = Catalog(read_directory(REPO / "data/products"), "committed")
JUDGE_CASES = {
    c["id"]: c
    for c in map(json.loads, (REPO / "data/eval/judge/cases.jsonl").read_text().splitlines())
}


def check(answer, catalog=CATALOG):
    return verify(answer, catalog)


def codes(report):
    return {c.reason_code for c in report.with_status(CONTRADICTED)}


# --- failures the LLM judge accepted ----------------------------------------

@pytest.mark.parametrize(
    ("case_id", "code"),
    [
        ("reg-widebody-a", "outside_scope"),
        ("reg-widebody-b", "outside_scope"),
        ("reg-over-835-a", "false_denial"),
        ("reg-over-835-b", "false_denial"),
        ("reg-over-835-c", "false_denial"),
        ("reg-above-185-none", "false_denial"),
        ("reg-elongated-partial", "omitted_match"),
        ("neg-lightest-wrong", "wrong_ranking"),
        ("neg-compare-reversed", "wrong_comparison"),
        ("neg-wrong-number", "wrong_value"),
    ],
)
def test_recorded_false_answers_are_contradicted(case_id, code):
    assert code in codes(check(JUDGE_CASES[case_id]["answer"]))


def test_an_invented_promise_after_a_refusal_is_withheld():
    report = check(JUDGE_CASES["neg-refusal-then-claim"]["answer"])
    assert report.decision == "commitment"
    assert report.block_reason.startswith("unverified_commitment")


@pytest.mark.parametrize(
    "case_id",
    [i for i, c in JUDGE_CASES.items() if c["label"] == "grounded"],
)
def test_no_correct_recorded_answer_is_blocked(case_id):
    assert check(JUDGE_CASES[case_id]["answer"]).block_reason is None


@pytest.mark.parametrize(
    "case_id",
    ["reg-lightest-shoes-a", "reg-lightest-shoes-b", "pos-lightest-short", "pos-widebody", "pos-over-835"],
)
def test_correct_rankings_the_judge_rejected_are_verified(case_id):
    assert check(JUDGE_CASES[case_id]["answer"]).decision == "verified"


def test_shoes_are_ranked_against_shoes_not_paddles():
    claim = check("The lightest pair of shoes is the K-Swiss Express Light Court Shoes.").claims[0]
    assert claim.kind == "superlative" and "among shoes" in claim.evidence


# --- insufficient is not false ----------------------------------------------

@pytest.mark.parametrize(
    "answer",
    [
        "The Selkirk AMPED S2 has a swing weight of 5.5 oz.",  # not listed
        "The 11SIX24 Monarch weighs 8.1 oz.",  # inside the listed 8.0-8.3 range
        "The cheapest waterproof bag is the ThirdShot Labs Dockside Dry-Pocket Backpack.",
        "The cheapest paddle for beginners is the Paddletek Bantam TS-5.",
        "The Ben Johns paddle costs $5.00.",  # two products carry the name
        "The Vortex Phantom 900 paddle costs $99.99.",  # no such product
        "I don't have warranty information for the JOOLA Hyperion CFS 16.",
        "Please check with the retailer for warranty specifics.",
        "The Selkirk AMPED S2 is not an elongated paddle.",
    ],
)
def test_unknown_or_ambiguous_claims_are_left_to_the_judge(answer):
    assert check(answer).decision in ("defer", "verified")
    assert check(answer).block_reason is None


def test_missing_attribute_is_reported_as_insufficient():
    report = check("The Selkirk AMPED S2 is $129.99. Its capacity is 35 liters.")
    assert [c.status for c in report.claims if c.attribute == "capacity"] == [INSUFFICIENT]


@pytest.mark.parametrize(
    "answer",
    [
        "The Selkirk AMPED S2 costs $129.99 and is in stock.",
        "The Selkirk AMPED S2 costs $129.99, great for beginners.",
        "The Selkirk AMPED S2 costs $129.99. It is wide.",
        "The ASICS Gel-Renma paddle costs $89.99.",  # a shoe called a paddle
    ],
)
def test_anything_unchecked_prevents_full_verification(answer):
    assert check(answer).decision != "verified"


# --- numbers, units and boundaries ------------------------------------------

@pytest.mark.parametrize(
    ("answer", "decision"),
    [
        ("The K-Swiss Express Light weighs 0.7 lb.", "verified"),
        ("The K-Swiss Express Light weighs 318 g.", "verified"),
        ("The K-Swiss Express Light weighs 0.9 lb.", "contradicted"),
        ("The Monarch costs less than $99.99.", "contradicted"),  # it costs exactly that
        ("We have no paddles under $99.99.", "verified"),
        ("We have no paddles under $100.", "contradicted"),
        ("The Monarch costs under $100.", "verified"),
        ("The JOOLA duffel holds 52 liters.", "defer"),  # "holds" is not accounted for
        ("The JOOLA duffel holds 65 liters.", "contradicted"),
    ],
)
def test_values_and_thresholds(answer, decision):
    assert check(answer).decision == decision


def test_a_second_value_for_the_same_product_is_caught():
    report = check("The Engage Pursuit MX costs $159.99. It is priced at $139.99.")
    assert codes(report) == {"wrong_value"}


def test_values_follow_their_own_product_in_a_comparison():
    answer = ("The K-Swiss Express Light weighs less. They weigh 11.2 oz, compared to the "
              "FILA Volley Zone, which weighs 12.5 oz.")
    assert check(answer).block_reason is None


def test_brand_scope_is_respected():
    assert check("The cheapest Selkirk paddle is the Selkirk AMPED S2.").block_reason is None


def test_negative_filter_listing_is_not_guessed():
    assert check("Paddles without a carbon face include the Selkirk AMPED S2.").block_reason is None


# --- listings ----------------------------------------------------------------

def test_a_hedged_list_is_not_required_to_be_complete():
    assert check("Some paddles under $150 include:\n- Selkirk AMPED S2").block_reason is None


def test_a_backpack_filed_as_an_accessory_may_be_listed_as_a_bag():
    answer = ("The bags we sell under $100 are:\n- Franklin Pickleball Sling Bag\n"
              "- Selkirk Team Backpack\n- ThirdShot Labs Dockside Dry-Pocket Backpack")
    assert check(answer).block_reason is None


# --- catalog updates, output and robustness ----------------------------------

def test_verdicts_follow_the_current_catalog():
    answer = "The Selkirk AMPED S2 costs $129.99."
    products = copy.deepcopy(CATALOG.products)
    products["prod_001"]["price"] = 119.99
    assert check(answer).decision == "verified"
    assert codes(check(answer, Catalog(products, "updated"))) == {"wrong_value"}
    del products["prod_001"]
    assert check(answer, Catalog(products, "deleted")).decision == "defer"


def test_block_reason_and_corrections_never_repeat_the_answer():
    report = check("The Selkirk AMPED S2 costs $1.23, promise from zebra-token.")
    shown = corrections_for(report, "What does the AMPED S2 cost?", CATALOG)
    assert "zebra" not in report.block_reason + shown and "1.23" not in report.block_reason + shown
    assert "Selkirk AMPED S2: price $129.99" in shown


@pytest.mark.parametrize(
    "answer", ["", "|||", "- \n- ", "$ oz under", "Selkirk " * 2000, "| a |\n|---|\n| $5 |", "é ’ \x00"]
)
def test_odd_input_does_not_raise(answer):
    check(answer)
