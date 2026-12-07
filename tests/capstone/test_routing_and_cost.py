"""Routing (including the opt-in budget tier) and cost accounting."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.config import settings
from src.cost.tracker import breakdown
from src.gateway.classifier import classify
from src.gateway.router import select_model
from src.models import TokenUsage
from src.pricing import MODEL_PRICING, compute_cost

from tests.capstone._load import load

cost_report = load("scripts/cost_report.py")
projection = load("scripts/cost_projection.py")
seed = load("scripts/seed_cost_log.py")


def _completion(content, usage=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=usage
    )


def _record(kind, model, prompt=1000, completion=200, **extra):
    usage = TokenUsage(prompt_tokens=prompt, completion_tokens=completion)
    return {
        "model": model, "query_type": kind, "prompt_tokens": prompt,
        "completion_tokens": completion, "cost_usd": compute_cost(model, usage), **extra,
    }


@pytest.mark.parametrize("content", ["[1]", '"simple"', "42"])
def test_classifier_handles_json_that_is_not_an_object(content):
    with patch("src.gateway.classifier._client") as client:
        client.chat.completions.create.return_value = _completion(content)
        assert classify("q") == "complex"


def test_classifier_call_is_cost_logged():
    usage = SimpleNamespace(prompt_tokens=200, completion_tokens=20)
    with patch("src.gateway.classifier._client") as client, \
         patch("src.gateway.classifier.log_request") as log:
        client.chat.completions.create.return_value = _completion('{"classification":"simple"}', usage)
        classify("q")
    assert log.call_args.args[3] == "classification"
    assert log.call_args.args[2] == pytest.approx((200 * 0.15 + 20 * 0.60) / 1e6)


def test_budget_label_ignored_when_tier_disabled(monkeypatch):
    monkeypatch.setattr(settings, "model_budget", "")
    with patch("src.gateway.classifier._client") as client:
        client.chat.completions.create.return_value = _completion('{"classification":"budget"}')
        assert classify("q") == "complex"
        prompt = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert "budget" not in prompt
    assert select_model("budget") == settings.model_simple


def test_budget_tier_routes_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "model_budget", "gpt-4.1-nano")
    with patch("src.gateway.classifier._client") as client:
        client.chat.completions.create.return_value = _completion('{"classification":"budget"}')
        assert classify("q") == "budget"
        prompt = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert '"budget"' in prompt
    assert select_model("budget") == "gpt-4.1-nano"
    assert "gpt-4.1-nano" in MODEL_PRICING


def test_unknown_model_fails_loudly_rather_than_logging_zero():
    with pytest.raises(KeyError):
        compute_cost("not-a-model", TokenUsage(prompt_tokens=1, completion_tokens=1))


def test_routing_only_savings_charges_the_classifier_against_routing():
    records = [
        _record("simple", "gpt-4o-mini"),
        _record("classification", "gpt-4o-mini", 100, 10),
        _record("hallucination_check", "gpt-4o-mini", 500, 50),
    ]
    actual, baseline, saved, pct = cost_report.routing_savings(records, "gpt-4o")
    assert actual == pytest.approx(sum(r["cost_usd"] for r in records))
    assert baseline == pytest.approx(0.0045 + records[2]["cost_usd"])
    assert saved == pytest.approx(baseline - actual)
    assert pct == pytest.approx(saved / baseline * 100)


def test_routing_savings_with_zero_baseline_is_safe():
    assert cost_report.routing_savings([], "gpt-4o") == (0, 0, 0, 0.0)


def test_report_separates_synthetic_from_real(tmp_path, capsys):
    log = tmp_path / "c.jsonl"
    rows = [_record("simple", "gpt-4o-mini", synthetic=True), _record("complex", "gpt-4o")]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))
    cost_report.main(["--log", str(log)])
    out = capsys.readouterr().out
    assert "1 real, 1 synthetic" in out
    assert "real entries only" in out
    assert breakdown(rows)["synthetic_requests"] == 1


def test_seeded_entries_are_marked_synthetic(tmp_path):
    log = tmp_path / "seed.jsonl"
    seed.main(["--path", str(log), "--target", "10"])
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(rows) == 10 and all(r["synthetic"] for r in rows)


def test_projection_excludes_synthetic_by_default(tmp_path):
    log = tmp_path / "c.jsonl"
    log.write_text(json.dumps(_record("simple", "gpt-4o-mini", synthetic=True)) + "\n")
    assert projection.main(["--log", str(log), "--output", str(tmp_path / "p.md")]) == 1
    assert not (tmp_path / "p.md").exists()


def test_projection_scales_per_query_cost():
    tiered, base, n = projection.per_query_costs([_record("simple", "gpt-4o-mini")], "gpt-4o")
    assert (tiered, base, n) == (pytest.approx(0.00027), pytest.approx(0.0045), 1)
