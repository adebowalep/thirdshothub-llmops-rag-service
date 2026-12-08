"""Regression tests: structural PII never leaves the service in an answer."""

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.gateway.app import create_app
from src.guardrails.redaction import StreamRedactor, redact_response, redact_text
from src.models import QueryResponse, Source, TokenUsage

SECRETS = [
    "jane.doe@example.com",
    "415-555-1234",
    "(415) 555 1234",
    "+1 415 555 1234",
    "123-45-6789",
    "4111 1111 1111 1111",
    "GB29 NWBK 6016 1331 9268 19",
    "192.168.10.24",
    # Invented, and split so that secret scanners ignore this file.
    "sk-test-" + "ZQ7fakeFAKEfake0000",
    "ghp_" + "fakeFAKEfake0000fakeFAKE",
]
TEXTS = [f"Sure. Contact {s} for help with the paddle." for s in SECRETS] + [
    f"The value is {s}" for s in SECRETS
]


def _stream_through(chunks):
    redactor = StreamRedactor()
    pieces = [redactor.feed(c) for c in chunks]
    pieces.append(redactor.flush())
    return [p for p in pieces if p]


@pytest.mark.parametrize("text", TEXTS)
def test_stream_redaction_matches_whole_text_redaction_for_every_split(text):
    expected = redact_text(text)[0]
    assert expected != text
    splits = [[text[:i], text[i:]] for i in range(len(text) + 1)] + [list(text)]
    for chunks in splits:
        assert "".join(_stream_through(chunks)) == expected, chunks


@pytest.mark.parametrize("secret", SECRETS)
def test_no_fragment_of_a_value_is_released_early(secret):
    pieces = _stream_through(list(f"Contact {secret} today."))
    # No released piece may contain even the first six characters of the value.
    assert not any(secret[:6] in piece for piece in pieces)


def test_ordinary_prose_is_released_without_waiting_for_the_end():
    redactor = StreamRedactor()
    assert redactor.feed("The Selkirk ") == "The Selkirk "
    assert redactor.feed("paddle ") == "paddle "


def test_catalog_and_reference_answers_are_not_altered():
    """False-positive check on real project text."""
    from pathlib import Path

    from src.vectordb.chunker import chunk_product

    root = Path(__file__).resolve().parents[2]
    for path in sorted((root / "data/products").glob("*.json")):
        text = chunk_product(json.loads(path.read_text()))[0]["text"]
        assert redact_text(text) == (text, []), path.name


def _leaky_response():
    return QueryResponse(
        answer="Email jane.doe@example.com.",
        sources=[Source(doc_id="p1", chunk_text="Supplier phone 415-555-1234.", similarity_score=0.9)],
        confidence=0.9,
        model="gpt-4o-mini",
        tokens=TokenUsage(prompt_tokens=1, completion_tokens=1),
        cost_usd=0.0,
    )


def test_redact_response_covers_answer_and_sources():
    safe, kinds = redact_response(_leaky_response())
    assert kinds == ["email", "phone"]
    assert "jane.doe" not in safe.model_dump_json()
    assert "555-1234" not in safe.model_dump_json()


def test_query_route_redacts_before_caching_and_returning():
    with patch("src.gateway.routes.cache_lookup", return_value=None), \
         patch("src.gateway.routes.route_query", return_value=_leaky_response()), \
         patch("src.gateway.routes.check_hallucination", return_value=None), \
         patch("src.gateway.routes.is_off_topic", return_value=None), \
         patch("src.gateway.routes.cache_store") as store:
        body = TestClient(create_app()).post("/query", json={"question": "Who do I email?"}).json()
    assert "jane.doe" not in json.dumps(body)
    assert body["blocked_by"] == "output_pii_redacted: email,phone"
    assert "jane.doe" not in store.call_args.args[1].model_dump_json()


def test_blocked_reason_quoting_the_answer_is_redacted():
    with patch("src.gateway.routes.cache_lookup", return_value=None), \
         patch("src.gateway.routes.route_query", return_value=_leaky_response()), \
         patch("src.gateway.routes.check_hallucination",
               return_value="hallucination: jane.doe@example.com is not in the source"):
        body = TestClient(create_app()).post("/query", json={"question": "Who?"}).json()
    assert "jane.doe" not in json.dumps(body)
