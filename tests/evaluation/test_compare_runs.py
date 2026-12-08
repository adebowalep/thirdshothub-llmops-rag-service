import sys

from tests.capstone._load import ROOT, load

sys.path.insert(0, str(ROOT / "scripts"))
compare = load("scripts/compare_runs.py")


def _run(complete):
    rows = [
        {"id": f"q{i}", "category": "single", "split": "reserved", "failed": False, "complete": value}
        for i, value in enumerate(complete)
    ]
    return {"rows": rows, "estimated_usd": 0.01, "manifest": {"server_commit": "abc"}}


def _data(**versions):
    return {
        name: {"live": runs, "rows": [r["rows"] for r in runs], "ragas": []}
        for name, runs in versions.items()
    }


def test_repetitions_are_averaged_per_question_before_pairing():
    text = compare.report(_data(
        original=[_run([False, False]), _run([False, False])],
        previous=[_run([True, True])],
        hardened=[_run([True, False]), _run([True, True])],
    ), 2)
    assert "| complete | original | 2 | +0.750 |" in text
    assert "| complete | previous | 2 | -0.250 |" in text
    assert "0.750 (0.500 to 1.000)" in text


def test_missing_scores_are_left_out_not_counted_as_zero():
    rows = [{"id": "a", "recall": float("nan")}, {"id": "b"}]
    assert compare.per_question([rows], ("recall",)) == {"per_row": []}
