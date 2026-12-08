"""The live privacy check must be able to see a leak. No Phoenix or models here."""

import json
import sqlite3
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


def test_database_reader_reports_a_leak_and_the_attribute_keys(tmp_path):
    db = sqlite3.connect(tmp_path / "phoenix.db")
    db.execute("create table spans (name text, attributes text)")
    leaked = {"output": {"value": fake_openai.SENSITIVE["email"]}, "llm": {"model_name": "m"}}
    db.execute("insert into spans values (?, ?)", ("x", json.dumps(leaked)))
    db.commit()
    db.close()
    text, spans, keys = check.read_phoenix(tmp_path)
    assert spans == 1 and check.found_in(text) == ["email"]
    assert keys == ["llm.model_name", "output.value"]


def test_fake_model_misbehaves_on_demand():
    def ask(question):
        return fake_openai.reply_for(
            [{"role": "system", "content": "answer"}, {"role": "user", "content": question}])

    assert ask("q [crash]")[0] == "crash"
    assert ask("q [cut]")[0] == "cut"
    answer = ask("q [unsupported]")[1]
    verdict = fake_openai.reply_for([{"role": "user", "content": f"fact-checking judge {answer}"}])
    assert json.loads(verdict[1])["verdict"] == "NOT_SUPPORTED"
