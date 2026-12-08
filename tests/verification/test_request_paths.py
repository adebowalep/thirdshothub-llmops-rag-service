"""The fact-checker inside POST /query and /query/stream. The model is faked."""

import json
import runpy
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src import metrics
from src.catalog.store import Catalog
from src.config import settings
from src.gateway.app import create_app
from src.guardrails.wrapper import SAFE_FILTERED_MESSAGE
from src.models import QueryResponse, Source, TokenUsage

FALSE = "We have no paddles under $100."
TRUE = "The Selkirk AMPED S2 costs $129.99."
PROSE = "The Selkirk AMPED S2 feels forgiving at the net."
# Phrased so that the exact catalog path does not take it.
QUESTION = "Could you talk me through the AMPED S2 for my uncle?"
ASKS_UNDER_100 = "Looking for paddles under $100."  # reaches the model; matches FALSE
SOURCE = Source(doc_id="prod_001", chunk_text="Selkirk AMPED S2", similarity_score=0.9)


def _generated(answer):
    return QueryResponse(
        answer=answer, sources=[SOURCE], confidence=0.9, model="gpt-4o-mini",
        tokens=TokenUsage(prompt_tokens=1, completion_tokens=1), cost_usd=0.0,
    )


@contextmanager
def _query(answer, judge=None, question=QUESTION):
    with patch("src.gateway.routes.cache_lookup", return_value=None), \
         patch("src.gateway.routes.cache_store") as store, \
         patch("src.gateway.routes.route_query", return_value=_generated(answer)), \
         patch("src.gateway.routes.check_hallucination", return_value=judge) as judged, \
         patch("src.gateway.routes.is_off_topic", return_value=None) as off_topic:
        response = TestClient(create_app()).post("/query", json={"question": question})
        yield response.json(), judged, store, off_topic


def test_contradiction_is_withheld_corrected_and_never_cached():
    with _query(FALSE, question=ASKS_UNDER_100) as (body, judged, store, _):
        assert body["blocked_by"] == "catalog_contradiction: false_denial"
        assert body["answer"].startswith(SAFE_FILTERED_MESSAGE)
        assert "11SIX24 Monarch All Court 16mm: price $99.99" in body["answer"]
        assert FALSE not in body["answer"] and body["sources"] == []
        judged.assert_not_called()  # a judge cannot overrule the records
        store.assert_not_called()


def test_a_correction_the_customer_did_not_ask_for_is_left_out():
    with _query(FALSE) as (body, *_):
        assert body["answer"] == SAFE_FILTERED_MESSAGE
        assert body["blocked_by"] == "catalog_contradiction: false_denial"


def test_verified_answer_skips_the_judge_but_not_the_other_checks():
    with _query(TRUE) as (body, judged, store, off_topic):
        assert body["answer"] == TRUE and body["blocked_by"] is None
        judged.assert_not_called()
        off_topic.assert_called_once()
        store.assert_called_once()


def test_unverifiable_prose_still_goes_to_the_judge():
    with _query(PROSE, judge="hallucination: no") as (body, judged, store, _):
        judged.assert_called_once()
        assert body["blocked_by"].startswith("hallucination:")
        assert body["answer"] == SAFE_FILTERED_MESSAGE
        store.assert_not_called()


def test_switching_the_checker_off_restores_the_judge_alone(monkeypatch):
    monkeypatch.setattr(settings, "fact_check", False)
    with _query(FALSE) as (body, judged, _, _off):
        judged.assert_called_once()
        assert body["answer"] == FALSE


def test_a_broken_checker_falls_back_to_the_judge():
    before = metrics.snapshot().get("fact_check_errors", 0)
    with patch("src.verification.guard.verify", side_effect=RuntimeError("secret detail")), \
         _query(TRUE) as (body, judged, _, _off):
        judged.assert_called_once()
        assert body["answer"] == TRUE
    assert metrics.snapshot()["fact_check_errors"] == before + 1


def _stream(answer, strict, monkeypatch):
    def pieces(*_args, **_kwargs):
        yield answer
        yield (answer, TokenUsage(prompt_tokens=1, completion_tokens=1), 0.0)

    monkeypatch.setattr(settings, "stream_buffer_until_checked", strict)
    with patch("src.optimization.routes.classify", return_value="simple"), \
         patch("src.optimization.routes.retrieve", return_value=[SOURCE]), \
         patch("src.optimization.routes.stream_completion", side_effect=pieces), \
         patch("src.optimization.routes.check_hallucination", return_value=None) as judged, \
         patch("src.optimization.routes.is_off_topic", return_value=None), \
         patch("src.optimization.routes.log_request"):
        text = TestClient(create_app()).post("/query/stream", json={"question": QUESTION}).text
    events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
    tokens = "".join(e["content"] for e in events if e["type"] == "token")
    return tokens, events[-1]["response"], judged


def test_strict_stream_releases_no_contradicted_text(monkeypatch):
    tokens, done, judged = _stream(FALSE, True, monkeypatch)
    assert tokens == "" and FALSE not in done["answer"]
    assert done["blocked_by"] == "catalog_contradiction: false_denial"
    judged.assert_not_called()


def test_interactive_stream_can_only_flag_it_afterwards(monkeypatch):
    tokens, done, _ = _stream(FALSE, False, monkeypatch)
    assert tokens.startswith(FALSE)
    assert done["blocked_by"].startswith("catalog_contradiction")


@pytest.mark.parametrize("strict", [True, False])
def test_verified_stream_is_delivered_without_the_judge(strict, monkeypatch):
    tokens, done, judged = _stream(TRUE, strict, monkeypatch)
    assert tokens == TRUE and done["blocked_by"] is None
    judged.assert_not_called()


def test_demo_scene_quotes_the_service_message_and_still_blocks(capsys):
    path = Path(__file__).resolve().parents[2] / "demo/fact_check_scene.py"
    scene = runpy.run_path(str(path))
    assert scene["SAFE_FILTERED_MESSAGE"] == SAFE_FILTERED_MESSAGE
    scene["main"]()
    assert "blocked_by: catalog_contradiction: false_denial" in capsys.readouterr().out


def test_corrections_are_redacted_like_any_other_output():
    record = {"product_id": "prod_x", "name": "Ping owner@example.com Paddle", "category": "paddles",
              "brand": "X", "price": 5.0, "specifications": {}}
    with patch("src.verification.verifier.load_catalog", return_value=Catalog({"prod_x": record}, "t")), \
         _query(FALSE, question=ASKS_UNDER_100) as (body, *_):
        assert "owner@example.com" not in body["answer"] and "From the catalog" in body["answer"]
