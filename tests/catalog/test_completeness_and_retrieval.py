"""Requested attributes are answered, and named products are always retrieved."""

import json
from pathlib import Path
from unittest.mock import patch

from src.models import Source
from src.rag.completeness import missing_details
from src.rag.retriever import confidence_of, retrieve

ROOT = Path(__file__).resolve().parents[2]
QUESTION = (
    "What face material and core does the ThirdShot Labs Nimbus K14 Paddle use, "
    "and what does it cost?"
)


def test_recorded_incomplete_answer_is_completed_from_the_catalog():
    """The real answer captured in evidence/ omitted the core and the price."""
    recorded = json.loads((ROOT / "evidence/query_structured.json").read_text())["answer"]
    extra = missing_details(QUESTION, recorded)
    assert "Core: 14 mm polypropylene honeycomb" in extra
    assert "Price: $159.50" in extra
    assert "Face material" not in extra


def test_complete_answer_is_left_alone():
    answer = "Aramid weave face, a 14 mm polypropylene honeycomb core, and it costs $159.50."
    assert missing_details(QUESTION, answer) == ""


def test_core_material_means_the_core_only():
    answer = "The Engage Pursuit MX uses a ControlPro polymer core."
    assert missing_details("What core material does the Engage Pursuit MX use?", answer) == ""


def test_unlisted_attribute_is_named_once():
    question = "What is the swing weight of the Selkirk AMPED S2?"
    assert "Swing weight: not listed" in missing_details(question, "It is a nice paddle.")
    assert missing_details(question, "The swing weight is not listed for this paddle.") == ""


def test_a_false_unavailable_claim_is_corrected():
    extra = missing_details(
        "What does the Selkirk AMPED S2 cost?", "I don't have information about its price."
    )
    assert "Price: $129.99" in extra


def test_questions_without_a_named_product_are_ignored():
    assert missing_details("What is the price of a good paddle?", "Several options.") == ""


def _semantic(*ids):
    return [Source(doc_id=i, chunk_text=i, similarity_score=0.5) for i in ids]


def _retrieve(question, results, top_k=3):
    with patch("src.rag.retriever.embed_query", return_value=[0.0]), \
         patch("src.rag.retriever.query", return_value=results):
        return retrieve(question, top_k=top_k)


def test_named_products_come_first_even_if_search_missed_them():
    sources = _retrieve(
        "Compare the Selkirk Vanguard and the Chorus Shapeshifter", _semantic("a", "b", "c")
    )
    assert [s.doc_id for s in sources] == ["prod_007", "prod_029", "a"]
    assert "Price: $249.99" in sources[0].chunk_text


def test_category_questions_see_every_candidate():
    sources = _retrieve("Which paddle suits a beginner?", _semantic("prod_001"))
    table = sources[-1]
    assert table.doc_id == "catalog:paddles" and table.chunk_text.count("\n- ") == 13
    assert confidence_of(sources) == 0.5  # the table is not a similarity score


def test_descriptive_questions_keep_plain_semantic_results():
    results = _semantic("x", "y")
    assert _retrieve("How do I stop my grip slipping?", results) == results
