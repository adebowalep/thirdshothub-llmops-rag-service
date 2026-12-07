"""The README's quoted example must stay identical to the captured evidence."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_example_answer_is_quoted_verbatim():
    answer = json.loads((ROOT / "evidence/routing_complex.json").read_text())["answer"]
    quoted = "\n".join(("> " + line).rstrip() for line in answer.strip().split("\n"))
    assert quoted in (ROOT / "README.md").read_text()


def test_catalog_example_is_what_the_code_returns():
    from src.catalog import answer_from_catalog, load_catalog, plan_query

    catalog = load_catalog()
    result = answer_from_catalog(plan_query("Which paddles cost less than $150?", catalog), catalog)
    assert f"```text\n{result.text}\n```" in (ROOT / "README.md").read_text()
