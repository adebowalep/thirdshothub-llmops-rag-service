"""Project observed per-query cost to a higher daily volume.

Uses real (non-synthetic) cost-log entries only, unless --allow-synthetic.
Every output is an estimate built on the stated assumptions.
"""

import argparse
import sys
from pathlib import Path

from src.cost.tracker import load_log
from src.models import TokenUsage
from src.pricing import compute_cost

ANSWER_TYPES = ("budget", "simple", "complex")
EVAL_RUN_USD = 0.03  # course estimate for one `make eval`


def per_query_costs(records: list[dict], baseline: str) -> tuple[float, float, int]:
    """``(tiered, baseline)`` cost per uncached query, and the answer count."""
    answers = [r for r in records if r.get("query_type") in ANSWER_TYPES]
    if not answers:
        raise ValueError("no answer-generation entries to project from")
    judge = sum(r["cost_usd"] for r in records if r.get("query_type") == "hallucination_check")
    tiered = sum(r["cost_usd"] for r in records)
    base = judge + sum(
        compute_cost(baseline, TokenUsage(prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"]))
        for r in answers
    )
    return tiered / len(answers), base / len(answers), len(answers)


def render(records: list[dict], daily: int, baseline: str, retry_rate: float) -> str:
    tiered, base, sample = per_query_costs(records, baseline)
    mix = {t: sum(1 for r in records if r.get("query_type") == t) for t in ANSWER_TYPES}
    lines = [
        f"**Estimate** for {daily:,} questions/day from {sample} observed uncached queries.",
        "",
        "Assumptions: routing mix " + ", ".join(f"{t} {n / sample:.0%}" for t, n in mix.items() if n)
        + f"; observed token counts and judge calls; {retry_rate:.0%} of queries retried once; "
        f"cache hits cost ~0 (embedding only); one ${EVAL_RUN_USD:.2f} evaluation per day; 30-day month.",
        "",
        f"| cache-hit rate | tiered / day | tiered / month | all-{baseline} / month | monthly saving |",
        "|---|---|---|---|---|",
    ]
    for hit_rate in (0.0, 0.2, 0.4, 0.6):
        volume = daily * (1 - hit_rate) * (1 + retry_rate)
        day = volume * tiered + EVAL_RUN_USD
        base_month = (volume * base + EVAL_RUN_USD) * 30
        lines.append(f"| {hit_rate:.0%} | ${day:,.2f} | ${day * 30:,.2f} | ${base_month:,.2f} | ${base_month - day * 30:,.2f} |")
    lines += [
        "",
        f"Average load is {daily / 86400:.2f} questions/s, but each uncached question makes about "
        "five API calls (embeddings, classifier, generation, judge), and peaks matter more than "
        "averages for rate limits.",
        "",
        "Operational risks: provider rate limits and tail latency at peak; a single-process embedded "
        "Chroma and file-based cost log that don't scale horizontally; stale cached answers; "
        "judge fail-open hiding errors during an outage; no hard spend ceiling in the service.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, default=None)
    parser.add_argument("--daily", type=int, default=10_000)
    parser.add_argument("--baseline", default="gpt-4o")
    parser.add_argument("--retry-rate", type=float, default=0.02)
    parser.add_argument("--allow-synthetic", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("evidence/cost_projection.md"))
    args = parser.parse_args(argv)

    records = load_log(args.log)
    if not args.allow_synthetic:
        records = [r for r in records if not r.get("synthetic")]
    try:
        report = render(records, args.daily, args.baseline, args.retry_rate)
    except ValueError as exc:
        print(f"Cannot project: {exc}. Run real queries first.", file=sys.stderr)
        return 1
    if args.allow_synthetic:
        report = "> Includes SYNTHETIC seed entries; not based on real traffic.\n\n" + report
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
