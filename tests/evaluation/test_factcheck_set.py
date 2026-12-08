"""The fact-checker benchmark is frozen: it must still match its builder and hashes."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import build_factcheck_cases as builder  # noqa: E402


def test_committed_cases_match_the_builder_and_manifest():
    manifest = json.loads((builder.OUT / "MANIFEST.json").read_text())
    built = builder.build()
    for split, expected in manifest["splits"].items():
        text = (builder.OUT / f"{split}.jsonl").read_text(encoding="utf-8")
        assert hashlib.sha256(text.encode()).hexdigest() == expected["sha256"]
        assert [json.loads(line) for line in text.splitlines()] == [
            c for c in built if c["split"] == split
        ]


def test_the_two_splits_share_no_answer():
    answers = {s: {c["answer"] for c in builder.build() if c["split"] == s} for s in ("dev", "reserved")}
    assert not answers["dev"] & answers["reserved"]
