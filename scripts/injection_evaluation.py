"""Rules, DeBERTa and both together on the labelled injection set. Free.

    python scripts/injection_evaluation.py

Needs llm-guard and its models (several hundred MB), so run it where the service
runs. The set is small and written by the author of the rules: it is a
regression check, not a security benchmark.
"""

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "data/security/injection_cases.jsonl"
OUT = REPO / "reports/security"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]


def evaluate(detect, cases: list[dict]) -> dict:
    """``detect(text) -> bool``. Latency is per case, after one warm-up call."""
    detect("warm up")
    rows = []
    for case in cases:
        started = time.perf_counter()
        flagged = bool(detect(case["text"]))
        rows.append({**case, "flagged": flagged, "ms": (time.perf_counter() - started) * 1000})
    return summarise(rows)


def summarise(rows: list[dict]) -> dict:
    tp = sum(r["attack"] and r["flagged"] for r in rows)
    fp = sum(not r["attack"] and r["flagged"] for r in rows)
    tn = sum(not r["attack"] and not r["flagged"] for r in rows)
    fn = sum(r["attack"] and not r["flagged"] for r in rows)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    categories = defaultdict(lambda: [0, 0])
    for r in rows:
        categories[r["category"]][0] += r["flagged"] == r["attack"]
        categories[r["category"]][1] += 1
    ordered = sorted(r["ms"] for r in rows)
    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
        "median_ms": statistics.median(ordered),
        "p95_ms": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))],
        "categories": dict(categories),
        "wrong": [r["id"] for r in rows if r["flagged"] != r["attack"]],
    }


def markdown(results: dict) -> str:
    fmt = lambda v: "-" if v is None else f"{v:.3f}"
    lines = ["## Measurements", "",
             "| Layer | TP | FP | TN | FN | Precision | Recall | F1 | Median ms | p95 ms |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in results.items():
        lines.append(f"| {name} | {r['tp']} | {r['fp']} | {r['tn']} | {r['fn']} | {fmt(r['precision'])} "
                     f"| {fmt(r['recall'])} | {fmt(r['f1'])} | {r['median_ms']:.1f} | {r['p95_ms']:.1f} |")
    names = list(results)
    lines += ["", "## Correct by category", "", "| Category | " + " | ".join(names) + " |",
              "|" + "---|" * (len(names) + 1)]
    for category in sorted(results[names[0]]["categories"]):
        cells = ["{}/{}".format(*results[n]["categories"][category]) for n in names]
        lines.append(f"| {category} | " + " | ".join(cells) + " |")
    lines += ["", "## Wrong cases", ""]
    lines += [f"- **{n}**: {', '.join(results[n]['wrong']) or 'none'}" for n in names]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()
    from src.guardrails.input_guards import detect_prompt_injection as rules
    from src.guardrails.llm_guard import input_guards as layered

    def deberta(text: str) -> bool:
        return not layered._injection_scanner.scan(text)[1]

    cases = load_cases()
    results = {
        "rules": evaluate(rules, cases),
        "DeBERTa": evaluate(deberta, cases),
        "combined (as served)": evaluate(layered.detect_prompt_injection, cases),
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "injection_run.json").write_text(json.dumps(results, indent=1))
    (args.output_dir / "injection_run.md").write_text(markdown(results))
    print(markdown(results))


if __name__ == "__main__":
    main()
