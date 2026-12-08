"""The live privacy check must be able to see a leak. No Phoenix or models here."""

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fake_openai  # noqa: E402
import verify_privacy_live as check  # noqa: E402


def test_planted_values_are_found_even_when_respaced():
    iban = fake_openai.SENSITIVE["iban"].replace(" ", "")
    assert check.found_in(f"x {iban} y") == ["iban"]
    assert check.found_in("nothing here") == []
    assert set(check.found_in(fake_openai.LEAK_ANSWER)) == set(fake_openai.SENSITIVE)


def test_reader_pages_through_phoenix_and_reports_a_leak(monkeypatch):
    leaked = {"output.value": fake_openai.SENSITIVE["email"], "llm": {"model_name": "m"}}
    pages = [{"data": [{"attributes": leaked}], "next_cursor": "c"},
             {"data": [{"attributes": {}}], "next_cursor": None}]
    asked = []

    def urlopen(url, timeout):
        asked.append(url)
        return io.BytesIO(json.dumps(pages[len(asked) - 1]).encode())

    monkeypatch.setattr(check.urllib.request, "urlopen", urlopen)
    text, spans, keys = check.read_phoenix("http://phoenix")
    assert spans == 2 and check.found_in(text) == ["email"]
    assert keys == ["llm.model_name", "output.value"]
    assert asked[1].endswith("&cursor=c")


def test_fake_model_misbehaves_on_demand():
    def ask(question):
        return fake_openai.reply_for(
            [{"role": "system", "content": "answer"}, {"role": "user", "content": question}])

    assert ask("q [crash]")[0] == "crash"
    assert ask("q [cut]")[0] == "cut"
    answer = ask("q [unsupported]")[1]
    verdict = fake_openai.reply_for([{"role": "user", "content": f"fact-checking judge {answer}"}])
    assert json.loads(verdict[1])["verdict"] == "NOT_SUPPORTED"


def test_a_clean_run_counts_only_if_the_control_leaked():
    def result(mode, leaked):
        return {"mode": mode, "leaked_into_phoenix": leaked}

    assert check.verdict([result("strict", []), result("control", [])]).startswith("INVALID")
    assert check.verdict([result("strict", []), result("control", ["email"])]).startswith("PASSED")
    assert check.verdict([result("strict", ["iban"]), result("control", ["iban"])]).startswith("FAILED")


def test_only_the_control_switches_the_filter_off():
    assert "safe_export" not in check.launch_code("strict")
    assert "safe_export" in check.launch_code("control")
    assert "detect_prompt_injection" in check.launch_code("interactive")
