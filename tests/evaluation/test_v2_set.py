"""The v2 set is frozen and its labels match the product files.

Nothing here sends a v2 question to the application: the reserved questions
must stay unseen by the system until a measured run.
"""

import json

from tests.capstone._load import load

builder = load("scripts/build_eval_v2.py")
harness = load("scripts/eval_harness.py")
V2 = builder.REPO / "data/eval/v2"


def test_committed_set_matches_its_manifest_and_generator():
    files = builder.render() if not builder.ITEMS else None
    committed = (V2 / "questions.jsonl").read_text(encoding="utf-8")
    manifest = json.loads((V2 / "MANIFEST.json").read_text())
    assert files is None or files["questions.jsonl"] == committed
    assert manifest["questions_sha256"] == __import__("hashlib").sha256(committed.encode()).hexdigest()
    assert manifest["catalog_sha256"] == builder.catalog_hash()


def test_set_is_large_varied_and_does_not_repeat_v1():
    v2 = harness.load_questions(V2 / "questions.jsonl")
    v1 = {q["question"].lower() for q in harness.load_questions()}
    assert len(v2) >= 75 and len({q["id"] for q in v2}) == len(v2)
    assert not [q["id"] for q in v2 if q["question"].lower() in v1]
    assert len(harness.load_questions(V2 / "questions.jsonl", "reserved")) >= 50


def test_reference_procedure_does_not_import_the_application():
    source = (builder.REPO / "scripts/build_eval_v2.py").read_text()
    assert "from src" not in source and "import src" not in source


def test_review_sheet_has_not_been_pre_approved():
    rows = (V2 / "review_sheet.csv").read_text().splitlines()
    assert len(rows) == 1 + len(harness.load_questions(V2 / "questions.jsonl"))
    assert all(row.endswith(",,") for row in rows[1:])
