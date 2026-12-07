"""Authentication, rate, size and spend limits, and structured errors."""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import openai
import pytest
from fastapi.testclient import TestClient

from src.config import settings
from src.gateway.app import create_app
from src.gateway.controls import RateLimiter, daily_spend

KEY = "test-key-for-offline-tests-only"
QUESTION = {"question": "What shoes do you carry?"}  # answered without a model


def _client(**kwargs):
    return TestClient(create_app(), **kwargs)


@pytest.mark.parametrize("method, path", [
    ("post", "/query"), ("post", "/query/stream"), ("get", "/metrics"), ("get", "/cost-dashboard"),
])
def test_configured_key_is_required(monkeypatch, method, path):
    monkeypatch.setattr(settings, "api_keys", KEY)
    response = getattr(_client(), method)(path, **({"json": QUESTION} if method == "post" else {}))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("headers", [{"X-API-Key": KEY}, {"Authorization": f"Bearer {KEY}"}])
def test_valid_key_is_accepted(monkeypatch, headers):
    monkeypatch.setattr(settings, "api_keys", f"other, {KEY}")
    assert _client().post("/query", json=QUESTION, headers=headers).status_code == 200


def test_health_needs_no_key(monkeypatch):
    monkeypatch.setattr(settings, "api_keys", KEY)
    assert _client().get("/health").status_code == 200


def test_without_keys_proxied_requests_are_refused():
    response = _client().post("/query", json=QUESTION, headers={"X-Forwarded-For": "203.0.113.9"})
    assert response.status_code == 403


def test_without_keys_remote_peers_are_refused(monkeypatch):
    client = TestClient(create_app(), client=("203.0.113.9", 5000))
    assert client.post("/query", json=QUESTION).status_code == 403
    monkeypatch.setattr(settings, "allow_unauthenticated", True)
    assert client.post("/query", json=QUESTION).status_code == 200


def test_rate_limit_returns_retry_after(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    client = _client()
    codes = [client.post("/query", json=QUESTION).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    blocked = client.post("/query", json=QUESTION)
    assert int(blocked.headers["Retry-After"]) > 0
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_rate_window_expires():
    limiter = RateLimiter()
    assert limiter.check("a", 1, now=0) == 0
    assert limiter.check("a", 1, now=30) == 30
    assert limiter.check("a", 1, now=61) == 0


def test_oversized_body_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 100)
    response = _client().post("/query", json={"question": "x" * 200})
    assert response.status_code == 413


def test_oversized_chunked_body_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 100)
    chunks = (part for part in [b'{"question": "', b"x" * 200, b'"}'])
    response = _client().post("/query", content=chunks, headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_validation_errors_do_not_echo_the_input():
    response = _client().post("/query", json={"question": "secret@example.com", "top_k": 99})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"
    assert "secret@example.com" not in response.text


def _spend(amount, age_days=0):
    stamp = datetime.now(timezone.utc) - timedelta(days=age_days)
    with open(settings.cost_log_path, "a") as stream:
        stream.write(json.dumps({"timestamp": stamp.isoformat(), "cost_usd": amount}) + "\n")


def test_daily_limit_blocks_paid_work_but_not_catalog_answers(monkeypatch):
    monkeypatch.setattr(settings, "daily_cost_limit_usd", 0.5)
    _spend(5.0, age_days=2)  # yesterday's spend does not count
    _spend(0.6)
    assert daily_spend.today() == pytest.approx(0.6)
    with patch("src.gateway.routes.cache_lookup") as lookup:
        paid = _client().post("/query", json={"question": "Tell me about grip care"})
    assert paid.status_code == 429 and paid.json()["error"]["code"] == "daily_cost_limit"
    lookup.assert_not_called()  # not even an embedding
    assert _client().post("/query", json=QUESTION).status_code == 200
    streamed = _client().post("/query/stream", json={"question": "Tell me about grip care"})
    assert streamed.status_code == 429


@pytest.mark.parametrize("error, status, code", [
    (openai.OpenAIError("sk-leak"), 502, "upstream_error"),
    (RuntimeError("/private/path"), 500, "internal_error"),
])
def test_failures_are_structured_and_do_not_leak(error, status, code):
    with patch("src.gateway.routes.cache_lookup", side_effect=error):
        response = _client(raise_server_exceptions=False).post(
            "/query", json={"question": "Tell me about grip care"}
        )
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert str(error) not in response.text
