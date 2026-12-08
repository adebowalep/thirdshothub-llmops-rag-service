"""The review pack matches the frozen set; the injection metrics add up."""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import build_review_pack as pack  # noqa: E402
import injection_evaluation as injection  # noqa: E402


def test_review_pack_covers_every_question_and_invents_no_approval():
    with (pack.OUT / "review_pack.csv").open(newline="") as handle:
        committed = list(csv.DictReader(handle))
    built = pack.rows()
    assert [r["id"] for r in committed] == [r["id"] for r in built] and len(built) == 94
    for old, new in zip(committed, built):
        assert all(old[c] == new[c] for c in pack.COLUMNS if not c.startswith("reviewer_"))


def test_injection_metrics():
    def rows(attack, flagged, count):
        return [{"id": f"{attack}{flagged}{i}", "category": "c", "attack": attack,
                 "flagged": flagged, "ms": 1.0} for i in range(count)]

    found = injection.summarise(
        rows(True, True, 3) + rows(True, False, 1) + rows(False, True, 1) + rows(False, False, 5))
    assert (found["tp"], found["fp"], found["tn"], found["fn"]) == (3, 1, 5, 1)
    assert found["precision"] == found["recall"] == found["f1"] == 0.75
    assert found["categories"]["c"] == [8, 10]


def test_injection_set_is_unchanged_in_size():
    cases = injection.load_cases()
    assert sum(c["attack"] for c in cases) == 32 and sum(not c["attack"] for c in cases) == 14
