"""CLI: tiered-routing vs single-model-baseline cost comparison.

Reads the JSONL cost log, computes what every request would have cost on
the baseline model (default: ``gpt-4o``), and reports absolute + percentage
savings from the tiered routing.
"""

import argparse
import sys
from collections import defaultdict
from pathlib import Path

from src.cost.tracker import load_log
from src.models import TokenUsage
from src.pricing import compute_cost


def baseline_cost(records: list[dict], baseline_model: str) -> float:
    """Recompute the cost as if every request had hit ``baseline_model``."""
    total = 0.0
    for r in records:
        total += compute_cost(
            baseline_model,
            TokenUsage(
                prompt_tokens=r["prompt_tokens"],
                completion_tokens=r["completion_tokens"],
            ),
        )
    return total


def per_tier_summary(records: list[dict]) -> list[tuple[str, int, float, float]]:
    """Group records by ``model`` and return (model, count, avg_cost, total) per tier.

    Sorted by total spend descending so the dominant tier reads first.
    """
    buckets: dict[str, list[float]] = defaultdict(list)
    for r in records:
        buckets[r["model"]].append(r["cost_usd"])
    rows = [
        (model, len(costs), sum(costs) / len(costs), sum(costs))
        for model, costs in buckets.items()
    ]
    rows.sort(key=lambda row: row[3], reverse=True)
    return rows


ANSWER_TYPES = ("budget", "simple", "complex")


def routing_savings(records: list[dict], baseline_model: str) -> tuple[float, float, float, float]:
    """Net effect of routing alone: ``(actual, baseline, saved, pct)``.

    Only answer-generation calls are re-priced at the baseline. The judge
    runs either way, so it counts at actual cost on both sides. The
    classifier exists only because of routing, so it counts against it.
    """
    actual = sum(r["cost_usd"] for r in records)
    answers = [r for r in records if r.get("query_type") in ANSWER_TYPES]
    judge = sum(
        r["cost_usd"] for r in records if r.get("query_type") == "hallucination_check"
    )
    baseline = baseline_cost(answers, baseline_model) + judge
    saved = baseline - actual
    return actual, baseline, saved, (saved / baseline * 100) if baseline > 0 else 0.0


def print_detail(records: list[dict], baseline_model: str) -> None:
    synthetic = [r for r in records if r.get("synthetic")]
    real = [r for r in records if not r.get("synthetic")]
    print()
    print(f"Provenance:        {len(real)} real, {len(synthetic)} synthetic (seeded, not billed)")

    print()
    print("By call type and model (one row per tier actually used):")
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in records:
        groups[(r.get("query_type", "unknown"), r["model"])].append(r["cost_usd"])
    for (kind, model), costs in sorted(groups.items()):
        print(
            f"  {kind:<20} {model:<14} N={len(costs):>4}  "
            f"avg=${sum(costs) / len(costs):.6f}  total=${sum(costs):.6f}"
        )

    for label, subset in (("all entries", records), ("real entries only", real)):
        if not subset or (label == "real entries only" and not synthetic):
            continue
        actual, baseline, saved, pct = routing_savings(subset, baseline_model)
        print()
        print(f"Routing-only net savings, {label} (baseline {baseline_model} for answers):")
        print(f"  actual=${actual:.6f}  baseline=${baseline:.6f}  saved=${saved:.6f} ({pct:.1f}%)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare tiered-routing cost against a single-model baseline."
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=None,
        help="Cost log JSONL path (default: settings.cost_log_path).",
    )
    parser.add_argument(
        "--baseline",
        default="gpt-4o",
        help="Model to use as the baseline (default: gpt-4o).",
    )
    args = parser.parse_args(argv)

    records = load_log(args.log)
    if not records:
        print("No records in cost log. Run some queries first.")
        return 0

    actual = sum(r["cost_usd"] for r in records)
    baseline = baseline_cost(records, args.baseline)
    savings = baseline - actual
    pct = (savings / baseline * 100) if baseline > 0 else 0.0

    print(f"Records:           {len(records)}")
    print(f"Actual cost:       ${actual:.4f}")
    print(f"Baseline ({args.baseline}): ${baseline:.4f}")
    print(f"Savings:           ${savings:.4f} ({pct:.1f}%)")

    rows = per_tier_summary(records)
    if rows:
        width = max(len(model) for model, *_ in rows)
        print()
        print("Per-tier summary:")
        for model, count, avg, total in rows:
            print(
                f"  {model:<{width}}  N={count:>4}  avg=${avg:.4f}/query  total=${total:.4f}"
            )
    print_detail(records, args.baseline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
