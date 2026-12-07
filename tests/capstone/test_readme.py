"""The README's quoted example must stay identical to the captured evidence."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_example_answer_is_quoted_verbatim():
    answer = json.loads((ROOT / "evidence/routing_complex.json").read_text())["answer"]
    quoted = "\n".join(("> " + line).rstrip() for line in answer.strip().split("\n"))
    assert quoted in (ROOT / "README.md").read_text()
