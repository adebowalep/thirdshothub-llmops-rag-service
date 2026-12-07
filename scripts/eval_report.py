"""Report on a saved RAGAS run, or gate a new run against stored floors.

    uv run python scripts/eval_report.py            # write report + floors
    uv run python scripts/eval_report.py --check    # exit 1 on regression
"""

import argparse
import json
import sys
from pathlib import Path

from src.evaluation.report import all_stats, check_thresholds, render_eval, thresholds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("reports/eval_results.json"))
    parser.add_argument("--report", type=Path, default=Path("reports/eval_report.md"))
    parser.add_argument("--floors", type=Path, default=Path("reports/regression_thresholds.json"))
    parser.add_argument("--check", action="store_true", help="Gate against --floors instead of writing them.")
    args = parser.parse_args(argv)

    if not args.results.exists():
        print(f"{args.results} not found. Run `make eval` first.", file=sys.stderr)
        return 2
    rows = json.loads(args.results.read_text())["rows"]

    if args.check:
        if not args.floors.exists():
            print(f"{args.floors} not found. Run `make eval-report` on a baseline first.", file=sys.stderr)
            return 2
        failures = check_thresholds(rows, json.loads(args.floors.read_text()))
        for failure in failures:
            print(f"REGRESSION {failure}")
        print("Quality gate: " + ("FAIL" if failures else "PASS"))
        return 1 if failures else 0

    report = render_eval(rows)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report)
    args.floors.write_text(json.dumps(thresholds(all_stats(rows)), indent=2) + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
