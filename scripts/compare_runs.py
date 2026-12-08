"""Summarise repeated live runs of several versions. Free: reads result files only.

    python scripts/compare_runs.py reports/v2

Written before the first v2 results existed, so the measures were not chosen
after seeing them. Repetitions are averaged per question; intervals are a
seeded bootstrap over questions and do not cover run-to-run variation, which is
shown separately as the range of per-run means.
"""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from eval_harness import LIVE_COLUMNS, load_questions, paired_difference, summarise, table

REPO = Path(__file__).resolve().parents[1]
VERSIONS = ("original", "previous", "hardened")
DETERMINISTIC = ("complete", "recall", "precision", "refused_correctly", "guard_correct", "cache_correct")
JUDGED = ("faithfulness", "answer_relevancy")


def _number(value) -> bool:
    return isinstance(value, (bool, int, float)) and value == value  # drops NaN


def per_question(runs: list[list[dict]], metrics) -> dict:
    """{"per_row": [{"id", metric: mean over repetitions or None}]}"""
    values = defaultdict(lambda: defaultdict(list))
    for rows in runs:
        for row in rows:
            for metric in metrics:
                if _number(row.get(metric)):
                    values[row["id"]][metric].append(float(row[metric]))
    return {"per_row": [
        {"id": key, **{m: statistics.mean(found[m]) if found[m] else None for m in metrics}}
        for key, found in sorted(values.items())
    ]}


def run_means(runs: list[list[dict]], metric: str) -> list[float]:
    means = []
    for rows in runs:
        found = [float(r[metric]) for r in rows if _number(r.get(metric))]
        if found:
            means.append(statistics.mean(found))
    return means


def load(directory: Path) -> dict:
    data = {}
    for version in VERSIONS:
        live, judged = [], []
        for path in sorted(directory.glob(f"live_v2_{version}_r?.json")):
            live.append(json.loads(path.read_text()))
            scores = path.with_name(f"{path.stem}_ragas.json")
            if scores.exists():
                judged.append(json.loads(scores.read_text())["per_row"])
        data[version] = {"live": live, "rows": [r["rows"] for r in live], "ragas": judged}
    return data


def report(data: dict, expected: int) -> str:
    lines = ["## Runs", "",
             "| version | runs | questions per run | failed requests | commit | estimated USD |",
             "|---|---|---|---|---|---|"]
    for version, found in data.items():
        lines.append("| {} | {} | {} | {} | {} | {:.3f} |".format(
            version, len(found["rows"]),
            "/".join(str(len(r)) for r in found["rows"]) + f" of {expected}",
            sum(row.get("failed", False) for rows in found["rows"] for row in rows),
            ", ".join(sorted({run["manifest"]["server_commit"] for run in found["live"]})) or "-",
            sum(run["estimated_usd"] for run in found["live"]),
        ))
    for title, metrics, key in (("Deterministic scores", DETERMINISTIC, "rows"),
                                ("LLM-judge scores (RAGAS)", JUDGED, "ragas")):
        lines += ["", f"## {title}", "", "Mean of per-run means (lowest to highest run).", "",
                  "| measure | " + " | ".join(data) + " |", "|" + "---|" * (len(data) + 1)]
        for metric in metrics:
            cells = []
            for found in data.values():
                means = run_means(found[key], metric)
                cells.append(
                    f"{statistics.mean(means):.3f} ({min(means):.3f} to {max(means):.3f})"
                    if means else "-"
                )
            lines.append(f"| {metric} | " + " | ".join(cells) + " |")
    lines += ["", "## Paired change, hardened minus other", "",
              "| measure | against | questions | mean change | 95% interval |", "|---|---|---|---|---|"]
    for metrics, key in ((DETERMINISTIC, "rows"), (JUDGED, "ragas")):
        averaged = {v: per_question(data[v][key], metrics) for v in data}
        for metric in metrics:
            new = {r["id"] for r in averaged["hardened"]["per_row"] if r[metric] is not None}
            for other in ("original", "previous"):
                if not any(r["id"] in new and r[metric] is not None for r in averaged[other]["per_row"]):
                    continue
                n, mean, low, high = paired_difference(averaged[other], averaged["hardened"], metric)
                lines.append(f"| {metric} | {other} | {n} | {mean:+.3f} | {low:+.3f} to {high:+.3f} |")
    for version, found in data.items():
        pooled = [row for rows in found["rows"] for row in rows]
        if pooled:
            lines += ["", f"## {version}: per category, all repetitions pooled", "",
                      table(summarise(pooled, LIVE_COLUMNS))]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    questions = load_questions(REPO / "data/eval/v2/questions.jsonl", "reserved")
    text = report(load(args.directory), len(questions))
    (args.directory / "comparison.md").write_text(text)
    print(text)
