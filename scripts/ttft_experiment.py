"""Blocking vs streaming time-to-first-token on questions that bypass the cache.

``compare_ttft`` calls the pipeline directly, so the semantic cache is not
involved. Both sides include retrieval. Order is blocking then streaming.
"""

import statistics
import sys
from pathlib import Path

from src.config import settings
from src.optimization.streaming import compare_ttft

QUESTIONS = [
    "How should I look after the overgrip on a hot day?",
    "Which accessories would help me practise serves alone?",
    "What should I wear for a cold early-morning session?",
]
OUTPUT = Path("evidence/ttft_results.md")


def main() -> int:
    lines = [
        f"Model: `{settings.model_complex}`. One trial per question; indicative only.",
        "",
        "| question | blocking total (ms) | streaming TTFT (ms) | streaming total (ms) | TTFT saved (ms) | saved % |",
        "|---|---|---|---|---|---|",
    ]
    results = []
    for question in QUESTIONS:
        r = compare_ttft(question)
        results.append(r)
        lines.append(
            f"| {question} | {r['blocking']['total_ms']:.0f} | {r['streaming']['ttft_ms']:.0f} "
            f"| {r['streaming']['total_ms']:.0f} | {r['ttft_improvement_ms']:.0f} "
            f"| {r['ttft_improvement_pct']:.1f}% |"
        )
    lines += [
        "",
        f"Average TTFT saved: {statistics.fmean(r['ttft_improvement_ms'] for r in results):.0f} ms "
        f"({statistics.fmean(r['ttft_improvement_pct'] for r in results):.1f}%).",
    ]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
