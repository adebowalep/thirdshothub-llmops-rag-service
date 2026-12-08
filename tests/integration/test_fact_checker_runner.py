"""The live runner's provider: the spend ceiling and what it records. No network."""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fake_openai  # noqa: E402
import verify_fact_checker_live as runner  # noqa: E402

GENERATE = {"model": "gpt-4o-mini", "messages": [
    {"role": "system", "content": "context"}, {"role": "user", "content": "hello"}]}


def post(url: str, payload: dict) -> bytes:
    request = urllib.request.Request(
        url + "/chat/completions", json.dumps(payload).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer test-not-a-key"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read()


@pytest.fixture
def upstream():
    server = fake_openai.serve(0)
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    server.shutdown()
    server.server_close()


def test_stand_in_returns_the_injected_answer_both_ways():
    provider = runner.Provider(port=0)
    try:
        provider.inject = "No paddles cost more than $185."
        for stream in (False, True):
            text, usage = runner.read_reply(post(provider.url, {**GENERATE, "stream": stream}), stream)
            assert text == provider.inject and usage["prompt_tokens"]
        assert [c["kind"] for c in provider.calls] == ["generation", "generation"]
        assert provider.spent == 0
    finally:
        provider.close()


@pytest.mark.parametrize("stream", [False, True])
def test_pass_through_records_content_and_cost(upstream, stream):
    provider = runner.Provider(upstream, max_usd=1.0, port=0)
    try:
        post(provider.url, {**GENERATE, "stream": stream})
        assert provider.calls[0]["content"] == fake_openai.PLAIN_ANSWER
        assert provider.spent == pytest.approx((50 * 0.15 + 20 * 0.60) / 1e6)
    finally:
        provider.close()


def test_nothing_is_forwarded_past_the_ceiling(upstream):
    provider = runner.Provider(upstream, max_usd=0.000001, port=0)
    try:
        with pytest.raises(urllib.error.HTTPError):
            post(provider.url, GENERATE)
        assert provider.calls[0]["content"] == "refused: spend ceiling" and provider.spent == 0
    finally:
        provider.close()


def test_a_wrong_judge_or_missing_check_is_reported():
    seen = {"blocked_by": None, "cached": False, "generated": True, "decision": "verified",
            "judged": True, "model": "gpt-4o"}
    assert runner.invariant_problems("x", seen)
    assert not runner.invariant_problems("x", {**seen, "judged": False})
    assert runner.invariant_problems("x", {**seen, "decision": None})


def test_report_says_not_run_without_results(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "OUT", tmp_path)
    assert runner.report().count("**Not run.**") == 2


def test_live_mode_spends_nothing_without_approval(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["x", "live"])
    monkeypatch.setattr(runner, "run_live", lambda *_: pytest.fail("must not run"))
    runner.main()
    assert "Nothing sent" in capsys.readouterr().out


@pytest.mark.parametrize("item", [("live-name", "/query", False, "q"),
                                  runner.suite.Scenario("scenario-id", "correct", [])])
def test_launches_name_both_kinds_of_work(item, monkeypatch, tmp_path):
    """The first run against the real app crashed here, on a scenario."""
    monkeypatch.setattr(runner, "copy_project", lambda: tmp_path)
    monkeypatch.setattr(runner, "Server", lambda *_: type("S", (), {"stop": lambda self: None})())
    monkeypatch.setattr(runner, "read_traces", lambda *_: {})

    def fail(*_):
        raise RuntimeError("boom")

    records, _ = runner.launches(None, [(False, [item])], [], fail)
    assert records[0]["scenario"] in ("live-name", "scenario-id")
    assert records[0]["problems"] == ["runner error: RuntimeError: boom"]


def test_a_cached_answer_to_a_new_question_is_a_failure():
    """The first live run served one comparison the answer to another."""
    seen = {"blocked_by": None, "cached": True, "generated": False, "decision": None,
            "judged": False, "model": "gpt-4o"}
    assert runner.invariant_problems("comparison-player", seen)
    assert not runner.invariant_problems("repeat-first", seen)
