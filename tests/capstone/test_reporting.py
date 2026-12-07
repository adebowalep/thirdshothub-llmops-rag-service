"""Statistics, thresholds and the pre-registered top_k rule."""

import json

import pytest

from src.evaluation.report import (
    METRICS,
    all_stats,
    check_thresholds,
    lowest_metric,
    percentile,
    recommend_top_k,
    render_eval,
    render_topk,
    thresholds,
)

from tests.capstone._load import load

cli = load("scripts/eval_report.py")


def _rows(f=0.9, a=0.9, r=0.9, p=0.9, n=10):
    return [
        {"user_input": f"Which paddle {i}?" if i % 2 else f"Weight of item {i}?",
         "faithfulness": f, "answer_relevancy": a, "context_recall": r, "context_precision": p}
        for i in range(n)
    ]


def test_percentile_interpolates():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([0, 10], 10) == 1.0


def test_stats_count_nan_and_none_as_missing():
    rows = _rows(n=4)
    rows[0]["faithfulness"] = float("nan")
    rows[1]["faithfulness"] = None
    stats = all_stats(rows)["faithfulness"]
    assert (stats["n"], stats["missing"]) == (2, 2)


def test_lowest_metric_and_floor():
    stats = all_stats(_rows(p=0.6))
    assert lowest_metric(stats) == "context_precision"
    assert thresholds(stats)["context_precision"] == pytest.approx(0.55, abs=0.011)


def test_gate_passes_baseline_and_fails_regression():
    floors = thresholds(all_stats(_rows()))
    assert check_thresholds(_rows(), floors) == []
    assert check_thresholds(_rows(f=0.5), floors)[0].startswith("faithfulness")


def test_gate_fails_when_a_metric_is_all_missing():
    floors = thresholds(all_stats(_rows()))
    assert check_thresholds(_rows(r=float("nan")), floors) == ["context_recall: no usable values"]


def test_top_k_prefers_smaller_setting_within_margin():
    sweep = {3: _rows(), 5: _rows(r=0.91), 10: _rows(r=0.92)}
    assert recommend_top_k(sweep)["top_k"] == 3


def test_top_k_takes_clearly_better_setting_and_cites_deltas():
    sweep = {3: _rows(r=0.5, f=0.7), 5: _rows(), 10: _rows(p=0.7)}
    assert recommend_top_k(sweep)["top_k"] == 5
    report = render_topk(sweep)
    assert "Recommended top_k = 5" in report
    assert report.count("- Δ ") >= 2
    assert all(m in report for m in METRICS)


def test_top_k_excludes_setting_with_missing_metric():
    sweep = {3: _rows(r=float("nan")), 5: _rows(f=0.7)}
    assert recommend_top_k(sweep)["top_k"] == 5
    assert recommend_top_k({3: _rows(r=float("nan"))})["top_k"] is None
    assert "No recommendation" in render_topk({3: _rows(r=float("nan"))})


def test_eval_report_has_the_four_required_elements():
    report = render_eval(_rows(p=0.5))
    for needle in ("Lowest-scoring metric", "Plausible cause", "Regression threshold", "Action on violation",
                   "median", "10th percentile"):
        assert needle in report


def test_eval_cli_writes_floors_then_gates(tmp_path):
    results = tmp_path / "r.json"
    args = ["--results", str(results), "--report", str(tmp_path / "r.md"), "--floors", str(tmp_path / "f.json")]
    assert cli.main(args) == 2  # nothing measured yet
    results.write_text(json.dumps({"rows": _rows()}))
    assert cli.main(args) == 0
    assert cli.main([*args, "--check"]) == 0
    results.write_text(json.dumps({"rows": _rows(f=0.1)}))
    assert cli.main([*args, "--check"]) == 1
