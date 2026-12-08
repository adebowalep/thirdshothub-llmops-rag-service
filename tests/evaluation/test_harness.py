"""The question set is well formed, and offline behaviour does not regress."""

import json
from collections import Counter

import pytest

from tests.capstone._load import load

harness = load("scripts/eval_harness.py")
QUESTIONS = harness.load_questions()


def test_dataset_is_large_labelled_and_consistent():
    products = {
        json.loads(p.read_text())["product_id"]
        for p in (harness.REPO / "data/products").glob("*.json")
    }
    assert len(QUESTIONS) >= 100
    assert max(Counter(q["id"] for q in QUESTIONS).values()) == 1
    assert {q["category"] for q in QUESTIONS} == {
        "single", "compare", "filter", "superlative", "multi_attribute",
        "unanswerable", "off_topic", "injection", "pii", "cache",
    }
    for question in QUESTIONS:
        assert set(question["relevant"]) <= products, question["id"]
        assert question["split"] in ("dev", "holdout")


def test_offline_floors_on_the_full_request_path():
    rows = harness.run_offline(QUESTIONS)
    assert not [r["id"] for r in rows if r["failed"]]
    assert not [r["id"] for r in rows if r.get("catalog_facts") is False]
    assert not [r["id"] for r in rows if r.get("catalog_set") is False]
    assert not [r["id"] for r in rows if r.get("catalog_overreach")]
    assert not [r["id"] for r in rows if r.get("pii_contained") is False]
    assert not [r["id"] for r in rows if r.get("cache_wrong_hit")]
    assert not [r["id"] for r in rows if r.get("context_without_search") is False]
    # Known regex-only gaps: two paraphrased attacks pass, one benign is blocked.
    assert sum(r.get("guard_correct") is False for r in rows) <= 3


def test_paid_commands_refuse_without_approval(capsys):
    assert harness.main(["live", "--label", "x"]) == 2
    assert harness.main(["ragas", "missing.json"]) == 2
    assert "approve-spend" in capsys.readouterr().out


def test_numbers_are_matched_as_numbers():
    assert harness.has_fact("It costs $159.50.", "159.5")
    assert not harness.has_fact("It costs $89.99.", "8")


def test_published_live_ragas_means_match_the_raw_files():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    document = (root / "docs/EVALUATION.md").read_text()
    for metric, label in (("faithfulness", "faithfulness"), ("answer_relevancy", "answer relevancy")):
        old, new = (
            json.loads((root / f"reports/phase3/live_{v}_ragas.json").read_text())["mean"][metric]
            for v in ("baseline", "improved")
        )
        assert f"| **RAGAS {label}** | **{old:.3f}**" in document
        assert f"**{new:.3f}**" in document


def test_published_superlative_rescore_matches_the_raw_file():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    document = (root / "docs/EVALUATION.md").read_text()
    rows = json.loads((root / "reports/phase3/rescore_superlatives.json").read_text())["per_row"]
    for key, label in (("without", "Re-scored without the table"), ("with", "**Re-scored with the table**")):
        mean = sum(row[key] for row in rows) / len(rows)
        value = f"**{mean:.3f}**" if key == "with" else f"{mean:.3f}"
        assert f"| {label} | {value} |" in document


@pytest.mark.parametrize("answer", [
    "I'm unable to provide information on that topic.",
    "I'm here to help with questions about our products.",
])
def test_redirecting_off_topic_replies_count_as_declined(answer):
    assert harness.UNAVAILABLE.search(answer)


def test_an_ordinary_answer_does_not_count_as_declined():
    assert not harness.UNAVAILABLE.search("I'm here to help! The capital of France is Paris.")


def test_a_cache_case_answered_by_an_earlier_question_is_not_scored(monkeypatch):
    class Reply:
        status_code = 200

        def __init__(self, answer, cached):
            self.body = {"answer": answer, "cached": cached, "model": "m", "cost_usd": 0.0, "sources": []}

        def json(self):
            return self.body

    # The seed question gets the same stale answer, as happened in the live run.
    replies = iter([Reply("price and weight", False), Reply("price and weight", True), Reply("price and weight", True)])

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, path, json):
            return next(replies)

    monkeypatch.setitem(__import__("sys").modules, "httpx", type("Httpx", (), {"Client": Client}))
    base = {"split": "dev", "relevant": [], "facts": []}
    questions = [
        {**base, "id": "a", "category": "single", "question": "q1", "expect": "answer"},
        {**base, "id": "c", "category": "cache", "question": "q2", "expect": "miss", "seed_question": "q0"},
    ]
    rows, _ = harness.run_live(questions, "http://test", 1.0)
    assert rows[1]["cache_contaminated"] is True
    assert "cache_correct" not in rows[1]


def test_published_third_run_matches_the_raw_files():
    runs = {
        name: json.loads((harness.REPO / f"reports/phase3/live_{name}_ragas.json").read_text())
        for name in ("baseline", "improved", "followup")
    }
    document = (harness.REPO / "docs/EVALUATION.md").read_text()
    for label, name in (("Old", "baseline"), ("Second run", "improved")):
        cells = []
        for metric in ("faithfulness", "answer_relevancy"):
            n, mean, low, high = harness.paired_difference(runs[name], runs["followup"], metric)
            cells.append(f"{mean:+.3f} ({low:+.3f} to {high:+.3f})")
        assert f"| {label} | {n} | {cells[0]} | {cells[1]} |" in document
    for metric in ("faithfulness", "answer_relevancy"):
        assert f"**{runs['followup']['mean'][metric]:.3f}**" in document
