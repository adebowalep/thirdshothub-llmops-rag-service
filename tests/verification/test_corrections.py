"""A correction is shown only when it answers the question that was asked."""

import json
from pathlib import Path

import pytest

from src.catalog.store import Catalog, read_directory
from src.verification import verify
from src.verification.corrections import corrections_for

REPO = Path(__file__).resolve().parents[2]
CATALOG = Catalog(read_directory(REPO / "data/products"), "committed")


def shown(question: str, answer: str) -> str:
    report = verify(answer, CATALOG)
    assert report.block_reason, "the answer should be withheld whatever is shown"
    return corrections_for(report, question, CATALOG)


@pytest.mark.parametrize(
    ("question", "answer", "expected"),
    [
        ("Looking for paddles over 8.35 oz.", "There are no paddles heavier than 8.35 oz.",
         "Selkirk Vanguard Power Air: weight 8.4 oz"),
        ("Paddles above $185, what are my options?", "No paddles cost more than $185.",
         "Selkirk Vanguard Power Air: price $249.99"),
        ("What shape is the JOOLA Hyperion CFS 16?", "The JOOLA Hyperion CFS 16 is a widebody paddle.",
         "JOOLA Hyperion CFS 16: shape elongated"),
        ("Most expensive widebody paddle you stock?",
         "The most expensive widebody paddle we stock is the Selkirk Vanguard Power Air.",
         "Chorus Shapeshifter SX 16mm: price $189.00"),
    ],
)
def test_a_correction_that_answers_the_question_is_shown(question, answer, expected):
    assert expected in shown(question, answer)


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # The recorded flaw: the question says over, the answer talks about under.
        ("Could you check whether paddles over $160 are available?",
         "Here are the paddles available for under $160:\n- Paddletek Bantam TS-5"),
        # A different limit, category, and an extra restriction.
        ("Looking for paddles over $200.", "There are no paddles under $100."),
        ("Looking for shoes under $100.", "There are no paddles under $100."),
        ("Looking for waterproof bags under $100.", "There are no bags under $100."),
        ("Looking for fiberglass paddles under $100.", "There are no paddles under $100."),
        # A fact about a product the customer did not ask about.
        ("Which paddle suits a beginner?", "The JOOLA Hyperion CFS 16 is a widebody paddle."),
        # A ranking in the opposite direction.
        ("What is the cheapest widebody paddle?",
         "The most expensive widebody paddle we stock is the Selkirk Vanguard Power Air."),
    ],
)
def test_otherwise_the_answer_is_withheld_without_a_list(question, answer):
    assert shown(question, answer) == ""


def test_ranges_that_cross_the_limit_are_not_presented_as_settled():
    text = shown("Looking for paddles over 8.05 oz.", "There are no paddles over 8.05 oz.")
    assert "may also qualify: 11SIX24 Monarch All Court 16mm: weight 8.0-8.3 oz" in text


@pytest.mark.parametrize("name", ["dev", "reserved", "judge_cases", "recorded_v2"])
def test_decisions_still_match_the_published_results(name):
    """The published evaluation stays true only while the checker decides the same way."""
    lines = (REPO / f"reports/fact_checker/{name}_results.jsonl").read_text().splitlines()
    published = {r["id"]: (r["decision"], r["reason"]) for r in map(json.loads, lines)}
    if name == "recorded_v2":
        answers = {json.loads(line)["id"]: json.loads(line)["answer"] for line in lines}
    else:
        source = "judge/cases" if name == "judge_cases" else f"factcheck/v1/{name}"
        rows = map(json.loads, (REPO / f"data/eval/{source}.jsonl").read_text().splitlines())
        answers = {r["id"]: r["answer"] for r in rows}
    now = {i: verify(answers[i], CATALOG) for i in published}
    assert {i: (r.decision, r.block_reason) for i, r in now.items()} == published
