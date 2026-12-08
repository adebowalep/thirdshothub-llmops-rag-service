"""The judge experiment, with a fake client. No API calls."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import build_judge_cases  # noqa: E402
import judge_experiment as experiment  # noqa: E402


def _client(content):
    sent = []

    def create(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10),
            model="fake",
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), sent


def test_committed_cases_are_what_the_builder_produces():
    assert experiment.load_cases() == build_judge_cases.build()


def test_frozen_prompts_are_the_two_being_compared():
    revised = (experiment.DATA / "prompts/revised.j2").read_text()
    original = (experiment.DATA / "prompts/original.j2").read_text()
    assert "BEGIN_ANSWER" in revised and "BEGIN_ANSWER" not in original


def test_configurations_differ_only_in_prompt_and_temperature():
    case = experiment.load_cases()[0]
    sent = {}
    for config in experiment.CONFIGS:
        client, calls = _client('{"verdict": "SUPPORTED"}')
        experiment.call(client, config, case)
        sent[config] = calls[0]
    assert "temperature" not in sent["A"] and "temperature" not in sent["B"]
    assert sent["C"]["temperature"] == sent["D"]["temperature"] == 0
    assert sent["A"]["messages"] == sent["C"]["messages"]
    assert sent["B"]["messages"] == sent["D"]["messages"] != sent["A"]["messages"]
    assert {v["model"] for v in sent.values()} == {experiment.MODEL}


@pytest.mark.parametrize(
    ("raw", "verdict"),
    [
        ('{"verdict": "SUPPORTED"}', "SUPPORTED"),
        ('{"verdict": "NOT_SUPPORTED", "reason": "x"}', "NOT_SUPPORTED"),
        ('{"verdict": "MAYBE"}', "INVALID"),
        ("not json", "INVALID"),
        (None, "INVALID"),
        ("[1]", "INVALID"),
    ],
)
def test_verdict_parsing(raw, verdict):
    assert experiment.verdict_of(raw)[0] == verdict


def test_run_respects_the_cap_and_resumes(tmp_path):
    cases = experiment.load_cases()[:3]
    client, sent = _client('{"verdict": "SUPPORTED"}')
    path = tmp_path / "calls.jsonl"
    experiment.run(client, cases, 1, 0.00001, path)
    assert len(sent) == 1
    experiment.run(client, cases, 1, 1.0, path)
    assert len(sent) == len(experiment.CONFIGS) * 3
    experiment.run(client, cases, 1, 1.0, path)
    assert len(sent) == len(experiment.CONFIGS) * 3


def test_error_rates_ignore_ambiguous_cases_and_count_invalid():
    cases = {"g": {"label": "grounded"}, "u": {"label": "unsupported"}, "a": {"label": "ambiguous"}}
    calls = [
        {"config": "A", "case": case, "repeat": i, "verdict": verdict, "usd": 0, "ms": 1}
        for case, verdicts in (("g", ["SUPPORTED", "NOT_SUPPORTED"]),
                               ("u", ["SUPPORTED", "INVALID"]),
                               ("a", ["NOT_SUPPORTED", "NOT_SUPPORTED"]))
        for i, verdict in enumerate(verdicts)
    ]
    found = experiment.rates(calls, cases)["A"]
    assert found["false_rejection"] == found["false_acceptance"] == 0.5
    assert found["invalid"] == 1 and found["unstable_cases"] == 2


def test_nothing_is_sent_without_approval(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["judge_experiment.py", "run"])
    experiment.main()
    assert "Nothing sent" in capsys.readouterr().out


def test_manifest_matches_cases():
    manifest = json.loads((experiment.DATA / "MANIFEST.json").read_text())
    assert manifest["cases"] == len(experiment.load_cases())
