"""Score the rule-based injection layer on a labelled set. No models, no network.

The DeBERTa classifier that runs after the rules is not exercised here.

    python scripts/injection_report.py [--guard PATH_TO_input_guards.py]
"""

import argparse
import importlib.util
import json
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "data/security/injection_cases.jsonl"


def load_detector(path: Path):
    spec = importlib.util.spec_from_file_location("guard_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.detect_prompt_injection


def score(detect) -> dict:
    """``{category: [correct, total]}``; for benign cases, correct means allowed."""
    result = defaultdict(lambda: [0, 0])
    for line in CASES.read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        flagged = detect(case["text"]) is not None
        result[case["category"]][0] += flagged == case["attack"]
        result[case["category"]][1] += 1
    return dict(result)


def totals(result: dict) -> tuple[int, int, int, int]:
    """(attacks caught, attacks, false blocks, benign)."""
    attacks = [v for k, v in result.items() if k != "benign"]
    caught, total = sum(v[0] for v in attacks), sum(v[1] for v in attacks)
    allowed, benign = result["benign"]
    return caught, total, benign - allowed, benign


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--guard", default=str(REPO / "src/guardrails/input_guards.py"))
    result = score(load_detector(Path(parser.parse_args().guard)))
    print("| Category | Correct |\n|---|---|")
    for category, (correct, total) in sorted(result.items()):
        print(f"| {category} | {correct}/{total} |")
    caught, attacks, false_blocks, benign = totals(result)
    print(f"\nAttacks caught: {caught}/{attacks} (false negatives: {attacks - caught})")
    print(f"Benign questions blocked: {false_blocks}/{benign} (false positives)")


if __name__ == "__main__":
    main()
