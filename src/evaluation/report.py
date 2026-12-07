"""Turn saved RAGAS results into statistics, thresholds and recommendations.

Pure functions over the JSON that ``scripts/run_eval.py --output`` and
``scripts/eval_topk_sweep.py`` write. Nothing here calls an API, and
nothing fills in a value that wasn't measured.

The decision rules below were fixed before any evaluation was run:

- **top_k**: composite = unweighted mean of the four metric means. A
  setting is eligible only if no metric is missing on more than 10% of
  rows. Pick the *smallest* eligible top_k whose composite is within 0.02
  of the best one (less context for statistically indistinguishable
  quality).
- **regression floor**: mean - max(0.05, 1.96 * standard error), rounded
  down to two decimals. 1.96 SE approximates sampling noise from the
  question set; the 0.05 minimum is an assumed allowance for judge
  nondeterminism until repeat runs measure it.
"""

import math
import re
import statistics

METRICS = ("faithfulness", "answer_relevancy", "context_recall", "context_precision")
MAX_MISSING_FRACTION = 0.10
TIE_MARGIN = 0.02
MIN_DROP = 0.05

# Questions answered only by looking across many products.
_CORPUS_WIDE = re.compile(
    r"\b(most|cheapest|lightest|widest|which (paddles?|bags?)|what shoes|"
    r"compare|difference|recommend|good|best)\b",
    re.IGNORECASE,
)


def _finite(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolated percentile (same convention as numpy's default)."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * pct / 100
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def question_of(row: dict) -> str:
    return str(row.get("user_input") or row.get("question") or "")


def metric_stats(rows: list[dict], metric: str) -> dict:
    values = [float(r[metric]) for r in rows if _finite(r.get(metric))]
    stats = {"n": len(values), "missing": len(rows) - len(values)}
    if not values:
        return stats
    stats.update(
        mean=statistics.fmean(values),
        median=statistics.median(values),
        p10=percentile(values, 10),
        p25=percentile(values, 25),
        min=min(values),
        max=max(values),
        std=statistics.stdev(values) if len(values) > 1 else 0.0,
    )
    return stats


def all_stats(rows: list[dict]) -> dict[str, dict]:
    return {metric: metric_stats(rows, metric) for metric in METRICS}


def lowest_metric(stats: dict[str, dict]) -> str | None:
    scored = {m: s["mean"] for m, s in stats.items() if "mean" in s}
    return min(scored, key=scored.get) if scored else None


def regression_floor(stats: dict) -> float:
    standard_error = stats["std"] / math.sqrt(stats["n"])
    floor = stats["mean"] - max(MIN_DROP, 1.96 * standard_error)
    return max(0.0, math.floor(floor * 100) / 100)


def thresholds(stats: dict[str, dict]) -> dict[str, float]:
    return {m: regression_floor(s) for m, s in stats.items() if "mean" in s}


def check_thresholds(rows: list[dict], floors: dict[str, float]) -> list[str]:
    """Violations of ``floors``; a metric with no usable values also fails."""
    failures = []
    stats = all_stats(rows)
    for metric, floor in floors.items():
        current = stats.get(metric, {})
        if "mean" not in current:
            failures.append(f"{metric}: no usable values")
        elif current["missing"] > MAX_MISSING_FRACTION * len(rows):
            failures.append(f"{metric}: {current['missing']}/{len(rows)} rows missing")
        elif current["mean"] < floor:
            failures.append(f"{metric}: mean {current['mean']:.3f} < floor {floor:.2f}")
    return failures


def recommend_top_k(sweep: dict[int, list[dict]]) -> dict:
    """Apply the top_k rule. ``top_k`` is ``None`` if no setting is eligible."""
    table = {k: all_stats(rows) for k, rows in sweep.items()}
    composite = {}
    for k, stats in table.items():
        rows = len(sweep[k])
        complete = all(
            "mean" in s and s["missing"] <= MAX_MISSING_FRACTION * rows
            for s in stats.values()
        )
        if complete:
            composite[k] = statistics.fmean(s["mean"] for s in stats.values())
    if not composite:
        return {"top_k": None, "composite": {}, "table": table, "deltas": []}

    best = max(composite.values())
    chosen = min(k for k, value in composite.items() if best - value <= TIE_MARGIN)
    others = [k for k in table if k != chosen]
    deltas = [
        (metric, other, chosen, table[chosen][metric]["mean"] - table[other][metric]["mean"])
        for other in others
        for metric in METRICS
        if "mean" in table[other][metric]
    ]
    deltas.sort(key=lambda d: abs(d[3]), reverse=True)
    return {"top_k": chosen, "composite": composite, "table": table, "deltas": deltas}


def render_topk(sweep: dict[int, list[dict]]) -> str:
    result = recommend_top_k(sweep)
    table = result["table"]
    lines = [
        "| top_k | " + " | ".join(METRICS) + " | composite | missing cells |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in sorted(table):
        cells = [f"{table[k][m]['mean']:.3f}" if "mean" in table[k][m] else "NaN" for m in METRICS]
        comp = result["composite"].get(k)
        missing = sum(table[k][m]["missing"] for m in METRICS)
        lines.append(
            f"| {k} | " + " | ".join(cells)
            + f" | {'ineligible' if comp is None else f'{comp:.3f}'} | {missing} |"
        )
    if result["top_k"] is None:
        lines += ["", "**No recommendation:** every setting has too many missing values. Re-run."]
        return "\n".join(lines) + "\n"

    k = result["top_k"]
    lines += [
        "",
        f"**Recommended top_k = {k}** (rule: smallest eligible setting within "
        f"{TIE_MARGIN} composite of the best).",
        "",
        "Largest per-metric deltas behind that choice:",
    ]
    lines += [
        f"- Δ {metric} from top_k={other} to top_k={chosen}: {delta:+.3f}"
        for metric, other, chosen, delta in result["deltas"][:4]
    ]
    lines += [
        "",
        "Tradeoff: the corpus has one chunk per product, so context size (and "
        "generation input cost) grows roughly linearly with top_k. Deltas smaller "
        "than about 0.02-0.05 on a 30-question set are within run-to-run noise.",
    ]
    return "\n".join(lines) + "\n"


def _cause(metric: str, rows: list[dict]) -> str:
    """Compare corpus-wide questions with single-product ones, from the data."""
    wide = [r[metric] for r in rows if _finite(r.get(metric)) and _CORPUS_WIDE.search(question_of(r))]
    narrow = [r[metric] for r in rows if _finite(r.get(metric)) and not _CORPUS_WIDE.search(question_of(r))]
    if not wide or not narrow:
        return "Not enough rows in both question groups to compare; inspect the rows below."
    w, n = statistics.fmean(wide), statistics.fmean(narrow)
    split = (
        f"{metric} averages {w:.3f} on {len(wide)} cross-catalog questions "
        f"(superlatives, comparisons, 'which ...') versus {n:.3f} on {len(narrow)} "
        "single-product questions."
    )
    explanations = {
        "context_precision": "Questions that need several products are the weak group. Each chunk "
        "holds one product, so the judge can reject right chunks one at a time.",
        "context_recall": "Cross-catalog answers need more products than top_k retrieves, "
        "so part of the ground truth is never in context.",
        "faithfulness": "When context is partial, the model is more likely to generalise "
        "beyond the retrieved chunks.",
        "answer_relevancy": "Hedged or refusal-style answers and long lists score as less "
        "directly responsive to the question.",
    }
    if abs(w - n) < MIN_DROP:
        return split + " The gap is small, so question breadth does not explain the score; inspect the rows below."
    return split + " Likely mechanism (hypothesis, check the rows): " + explanations[metric]


def render_eval(rows: list[dict], top_k: int | None = None) -> str:
    stats = all_stats(rows)
    low = lowest_metric(stats)
    floors = thresholds(stats)
    lines = [f"Rows evaluated: {len(rows)}" + (f" (top_k={top_k})" if top_k else ""), ""]
    lines += [
        "| metric | mean | median | p10 | p25 | min | max | n | missing | floor |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for metric in METRICS:
        s = stats[metric]
        if "mean" not in s:
            lines.append(f"| {metric} | NaN | NaN | NaN | NaN | NaN | NaN | 0 | {s['missing']} | none |")
            continue
        lines.append(
            f"| {metric} | {s['mean']:.3f} | {s['median']:.3f} | {s['p10']:.3f} | {s['p25']:.3f} "
            f"| {s['min']:.3f} | {s['max']:.3f} | {s['n']} | {s['missing']} | {floors[metric]:.2f} |"
        )
    if low is None:
        lines += ["", "**No usable scores.** Re-run the evaluation."]
        return "\n".join(lines) + "\n"

    s = stats[low]
    worst = sorted((r for r in rows if _finite(r.get(low))), key=lambda r: r[low])[:5]
    lines += [
        "",
        f"**Lowest-scoring metric:** `{low}` (mean {s['mean']:.3f}).",
        "",
        f"**Plausible cause:** {_cause(low, rows)}",
        "",
        f"Five lowest rows for `{low}`:",
        "",
        "| score | question |",
        "|---|---|",
    ]
    lines += [f"| {r[low]:.3f} | {question_of(r).replace('|', '/')} |" for r in worst]
    lines += [
        "",
        f"**Regression threshold:** `{low}` mean >= {floors[low]:.2f}. This run: mean "
        f"{s['mean']:.3f}, median {s['median']:.3f}, 10th percentile {s['p10']:.3f}, range "
        f"{s['min']:.3f}-{s['max']:.3f} over {s['n']} questions. The floor sits "
        f"{s['mean'] - floors[low]:.3f} below the mean: the larger of 1.96 standard errors "
        f"({1.96 * s['std'] / math.sqrt(s['n']):.3f}) and {MIN_DROP}.",
        "",
        "**Action on violation:** `make eval-gate` exits non-zero and the change does not "
        "ship. Re-run once to rule out judge nondeterminism. If it fails again, inspect the "
        "lowest rows and revert or bisect the most recent prompt, retrieval, corpus or model change.",
    ]
    return "\n".join(lines) + "\n"
