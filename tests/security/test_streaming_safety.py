"""Regression tests for the streaming endpoint's output safety."""

import json
from contextlib import contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.config import settings
from src.gateway.app import create_app
from src.models import Source, TokenUsage

ANSWER = "Write to jane.doe@example.com now."


def _pieces(*_args, **_kwargs):
    for token in ["Write ", "to ", "jane.doe", "@example", ".com ", "now."]:
        yield token
    yield (ANSWER, TokenUsage(prompt_tokens=1, completion_tokens=1), 0.0)


@contextmanager
def _pipeline(flag=None, stream=_pieces):
    source = Source(doc_id="p1", chunk_text="Contact us.", similarity_score=0.9)
    with patch("src.optimization.routes.classify", return_value="simple"), \
         patch("src.optimization.routes.retrieve", return_value=[source]), \
         patch("src.optimization.routes.stream_completion", side_effect=stream), \
         patch("src.optimization.routes.check_hallucination", return_value=flag), \
         patch("src.optimization.routes.is_off_topic", return_value=None), \
         patch("src.optimization.routes.log_request"):
        yield TestClient(create_app())


def _events(client):
    response = client.post("/query/stream", json={"question": "Who do I write to?"})
    return [json.loads(l[6:]) for l in response.text.splitlines() if l.startswith("data: ")]


def test_streamed_tokens_and_final_answer_are_redacted():
    with _pipeline() as client:
        events = _events(client)
    assert "jane.doe" not in json.dumps(events)
    streamed = "".join(e["content"] for e in events if e["type"] == "token")
    assert streamed == events[-1]["response"]["answer"] == "Write to [REDACTED_EMAIL] now."


def test_default_mode_flags_but_cannot_retract():
    with _pipeline(flag="hallucination: unsupported") as client:
        events = _events(client)
    assert any(e["type"] == "token" for e in events)
    assert events[-1]["response"]["blocked_by"].startswith("hallucination: unsupported")


def test_buffered_mode_sends_no_tokens_for_a_flagged_answer(monkeypatch):
    monkeypatch.setattr(settings, "stream_buffer_until_checked", True)
    with _pipeline(flag="hallucination: unsupported") as client:
        events = _events(client)
    assert [e["type"] for e in events] == ["done"]
    assert "Write" not in events[0]["response"]["answer"]


def test_buffered_mode_releases_a_passing_answer(monkeypatch):
    monkeypatch.setattr(settings, "stream_buffer_until_checked", True)
    with _pipeline() as client:
        events = _events(client)
    assert events[-1]["type"] == "done"
    assert "".join(e["content"] for e in events[:-1]) == "Write to [REDACTED_EMAIL] now."


def test_provider_failure_becomes_a_generic_error_event():
    def explode(*_args, **_kwargs):
        raise RuntimeError("secret internal detail")

    with _pipeline(stream=explode) as client:
        events = _events(client)
    assert [e["type"] for e in events] == ["error"]
    assert "secret internal detail" not in json.dumps(events)
