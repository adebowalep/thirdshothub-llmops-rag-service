"""A withheld answer must leave a reason behind, with no answer text in it."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import eval_harness  # noqa: E402

from src import metrics  # noqa: E402
from src.guardrails.llm_judge import output_guards  # noqa: E402
from src.models import Source  # noqa: E402

ITEM = {"relevant": [], "facts": ["Vanguard"], "expect": "answer", "category": "filter"}


def _body(answer, blocked_by=None):
    return {"answer": answer, "model": "m", "cached": False, "cost_usd": 0,
            "sources": [], "blocked_by": blocked_by}


def test_rows_record_which_check_withheld():
    row = eval_harness._score_live(ITEM, _body("x", "off_topic: score"))
    assert row["blocked_by"] == "off_topic: score"


@pytest.mark.parametrize(("answer", "denies"), [
    ("I don't have any paddles listed over 8.35 oz. The Vanguard weighs 8.4 oz.", True),
    ("There are no paddles above that. The heaviest is the Vanguard.", True),
    ("The Vanguard weighs 8.4 oz. It has no edge guard.", False),
])
def test_false_denials_are_marked_beside_completeness(answer, denies):
    row = eval_harness._score_live(ITEM, _body(answer))
    assert row["complete"] is True and row["denies_a_match"] is denies


@pytest.mark.parametrize("reply", ['{"verdict": "MAYBE"}', "garbled"])
def test_unreadable_judge_replies_are_counted_separately(monkeypatch, reply):
    metrics.reset()
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
    )
    monkeypatch.setattr(output_guards._client.chat.completions, "create", lambda **_: response)
    monkeypatch.setattr(output_guards, "log_request", lambda *_: None)
    output_guards.check_hallucination("a", [Source(doc_id="p", chunk_text="c", similarity_score=1)])
    assert metrics.snapshot()["judge_invalid_responses"] == 1
