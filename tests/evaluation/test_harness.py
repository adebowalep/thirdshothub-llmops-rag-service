"""The question set is well formed, and offline behaviour does not regress."""

import json
from collections import Counter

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
