"""Rebuild docs/RESULTS.md and docs/assets/*.svg from committed evidence.

Standard library only, no API calls, deterministic (seeded bootstrap), so CI
can check that the published numbers still match the raw data.

    python scripts/analyze_evidence.py
"""

import importlib.util
import json
import random
import re
import statistics as st
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs/assets"
METRICS = ["faithfulness", "answer_relevancy", "context_recall", "context_precision"]
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GPT4O = (2.50, 10.00)  # USD per 1M input / output tokens, as in src/pricing.py


def _load(name: str, relative: str):
    """Import one source file without importing its package (no heavy deps)."""
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CROSS = _load("report", "src/evaluation/report.py")._CORPUS_WIDE

# Category-filter experiment. The rule lives here because the filter was not
# adopted: it changed no recall figure.
_CATEGORY_WORDS: dict[str, str] = {
    "paddles": r"paddles?",
    "balls": r"balls?",
    "bags": r"bags?|backpacks?|duffels?|slings?",
    "apparel": r"tees?|shirts?|shorts|skorts?|visors?|hoodies?|apparel|clothing",
    "accessories": r"overgrips?|lead tape|net|hopper|sleeve",
    "shoes": r"shoes?",
}
_PATTERNS = {
    name: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for name, words in _CATEGORY_WORDS.items()
}


def infer_category(question: str) -> str | None:
    found = [name for name, pattern in _PATTERNS.items() if pattern.search(question)]
    return found[0] if len(found) == 1 else None


def read_json(relative: str):
    return json.loads((ROOT / relative).read_text())


def bootstrap_ci(values: list[float], samples: int = 10_000) -> tuple[float, float]:
    """95% percentile bootstrap interval for the mean."""
    rng = random.Random(0)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(samples))
    return means[int(0.025 * samples)], means[int(0.975 * samples)]


# --- charts -------------------------------------------------------------------

def grouped_bars(path: str, title: str, note: str, groups: list[str],
                 series: list[tuple[str, str, list[float]]], maximum: float,
                 axis: str, fmt: str = "{:.2f}", tick: str = "{:.1f}") -> None:
    """Horizontal grouped bar chart with a labelled value axis and direct labels."""
    left, width, bar, gap = 190, 420, 16, 18
    top = 78 if len(series) > 1 else 58
    group_height = len(series) * (bar + 2) + gap
    plot_bottom = top + len(groups) * group_height - gap + 8
    height = plot_bottom + 46
    total = left + width + 90
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {height}" width="{total}" '
        f'height="{height}" role="img" aria-label="{escape(title)}" '
        'font-family="system-ui,-apple-system,Segoe UI,sans-serif" font-size="12">',
        f'<rect width="{total}" height="{height}" fill="#ffffff"/>',
        f'<text x="16" y="24" font-size="15" font-weight="600" fill="#191919">{escape(title)}</text>',
        f'<text x="16" y="42" fill="#666666">{escape(note)}</text>',
    ]
    if len(series) > 1:
        x = 16
        for name, colour, _ in series:
            out.append(f'<rect x="{x}" y="53" width="10" height="10" rx="2" fill="{colour}"/>')
            out.append(f'<text x="{x + 15}" y="62" fill="#191919">{escape(name)}</text>')
            x += 30 + 7 * len(name)
    for step in range(6):
        x = left + width * step / 5
        out.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{plot_bottom}" stroke="#e4e4e4"/>')
        out.append(f'<text x="{x:.1f}" y="{plot_bottom + 15}" text-anchor="middle" fill="#666666">'
                   f'{tick.format(maximum * step / 5)}</text>')
    out.append(f'<text x="{left + width / 2:.0f}" y="{plot_bottom + 34}" text-anchor="middle" fill="#191919">'
               f'{escape(axis)}</text>')
    for g, label in enumerate(groups):
        y = top + g * group_height
        mid = y + len(series) * (bar + 2) / 2 + 3
        out.append(f'<text x="{left - 10}" y="{mid}" text-anchor="end" fill="#191919">{escape(label)}</text>')
        for s, (name, colour, values) in enumerate(series):
            value = values[g]
            length = max(1.0, width * value / maximum)
            by = y + s * (bar + 2)
            out.append(
                f'<rect x="{left}" y="{by}" width="{length:.1f}" height="{bar}" rx="3" fill="{colour}">'
                f'<title>{escape(label)} — {escape(name)}: {fmt.format(value)}</title></rect>'
            )
            out.append(f'<text x="{left + length + 6:.1f}" y="{by + bar - 4}" fill="#191919">{fmt.format(value)}</text>')
    out.append(f'<line x1="{left}" y1="{top - 6}" x2="{left}" y2="{plot_bottom}" stroke="#999999"/>')
    out.append("</svg>")
    (ASSETS / path).write_text("\n".join(out) + "\n")


# --- analyses -----------------------------------------------------------------

def evaluation(lines: list[str]) -> None:
    rows = read_json("reports/eval_results.json")["rows"]
    sweep = {int(k): v for k, v in read_json("reports/topk_results.json").items()}
    wide = [r for r in rows if CROSS.search(r["user_input"])]
    narrow = [r for r in rows if not CROSS.search(r["user_input"])]

    lines += ["## RAGAS quality (measured, one run, 30 questions, top_k=5, gpt-4o)", "",
              f"| metric | mean | 95% bootstrap CI | single-product (n={len(narrow)}) | "
              f"cross-catalog (n={len(wide)}) | repeat run, same contexts |", "|---|---|---|---|---|---|"]
    for m in METRICS:
        values = [r[m] for r in rows]
        low, high = bootstrap_ci(values)
        repeat = st.fmean(r[m] for r in sweep[5])
        lines.append(f"| {m} | {st.fmean(values):.3f} | {low:.3f} – {high:.3f} | "
                     f"{st.fmean(r[m] for r in narrow):.3f} | {st.fmean(r[m] for r in wide):.3f} | {repeat:.3f} |")
    identical = sum(a["retrieved_contexts"] == b["retrieved_contexts"] for a, b in zip(rows, sweep[5]))
    lines += ["", f"The last column re-ran the same setting: {identical}/30 questions received identical "
              "contexts, so the differences between the two columns are generation and judge noise.",
              "", "![Bar chart: RAGAS scores are lower on cross-catalog than single-product questions](assets/eval_by_question_type.svg)",
              "", "*Source: [eval_results.json](../reports/eval_results.json).*", ""]
    grouped_bars("eval_by_question_type.svg", "RAGAS means by question type",
                 "One run, 30 questions, top_k=5. Source: reports/eval_results.json", METRICS,
                 [(f"single-product (n={len(narrow)})", BLUE, [st.fmean(r[m] for r in narrow) for m in METRICS]),
                  (f"cross-catalog (n={len(wide)})", ORANGE, [st.fmean(r[m] for r in wide) for m in METRICS])], 1.0, "Mean RAGAS score (0 to 1)")

    lines += ["## Retrieval depth (top_k)", "",
              "| top_k | " + " | ".join(METRICS) + " | composite | context characters per question |",
              "|---|" + "---|" * (len(METRICS) + 2)]
    composite = {k: [st.fmean(r[m] for m in METRICS) for r in v] for k, v in sweep.items()}
    for k, v in sorted(sweep.items()):
        chars = st.fmean(sum(len(c) for c in r["retrieved_contexts"]) for r in v)
        lines.append(f"| {k} | " + " | ".join(f"{st.fmean(r[m] for r in v):.3f}" for m in METRICS)
                     + f" | {st.fmean(composite[k]):.3f} | {chars:,.0f} |")
    lines += ["", "Paired bootstrap of the per-question composite difference:", ""]
    for a, b in [(3, 5), (10, 5), (10, 3)]:
        diff = [x - y for x, y in zip(composite[a], composite[b])]
        low, high = bootstrap_ci(diff)
        verdict = "includes zero" if low <= 0 <= high else "excludes zero"
        lines.append(f"- top_k {a} minus {b}: {st.fmean(diff):+.3f} (95% CI {low:+.3f} to {high:+.3f}; {verdict})")
    lines += ["", "No composite difference is distinguishable from zero on this set. top_k=3 is "
              "preferred on cost, not on demonstrated quality.", "",
              "![Bar chart: RAGAS scores are similar at top_k 3, 5 and 10](assets/topk_metrics.svg)", "",
              "![Bar chart: retrieved context grows with top_k](assets/topk_context.svg)", "",
              "*Source: [topk_results.json](../reports/topk_results.json).*", ""]
    grouped_bars("topk_metrics.svg", "RAGAS means by retrieval depth",
                 "One run per setting. Differences this small are within noise.", METRICS,
                 [(f"top_k={k}", c, [st.fmean(r[m] for r in sweep[k]) for m in METRICS])
                  for k, c in zip((3, 5, 10), (BLUE, ORANGE, AQUA))], 1.0, "Mean RAGAS score (0 to 1)")
    grouped_bars("topk_context.svg", "Context sent to the model per question",
                 "Mean characters of retrieved text. Source: reports/topk_results.json",
                 [f"top_k={k}" for k in (3, 5, 10)],
                 [("characters", BLUE, [st.fmean(sum(len(c) for c in r["retrieved_contexts"]) for r in sweep[k])
                                        for k in (3, 5, 10)])], 10_000, "Characters of retrieved text per question (mean)",
                 "{:,.0f}", "{:,.0f}")


def retrieval(lines: list[str]) -> None:
    """Product-level retrieval metrics from the recorded top-10 rankings."""
    catalog = {}
    for path in [*ROOT.glob("data/products/*.json"), *ROOT.glob("data/inbox-demo/*.json")]:
        product = json.loads(path.read_text())
        if "price" in product:
            catalog[product["name"]] = (product["product_id"], product["category"])
    ranked = {r["user_input"]: [catalog[c.split("\n", 1)[0]] for c in r["retrieved_contexts"]]
              for r in read_json("reports/topk_results.json")["10"]}
    labels = read_json("data/golden_relevance.json")["questions"]

    def recall(group, k, filtered):
        scores = []
        for item in group:
            hits = ranked[item["question"]]
            category = infer_category(item["question"]) if filtered else None
            top = [pid for pid, cat in hits if category in (None, cat)][:k]
            scores.append(len(set(top) & set(item["relevant"])) / len(item["relevant"]))
        return st.fmean(scores)

    wide = [i for i in labels if CROSS.search(i["question"])]
    narrow = [i for i in labels if not CROSS.search(i["question"])]
    lines += ["## Product retrieval (deterministic, from recorded embedding rankings)", "",
              "Recall of the products named in each reference answer "
              "(`data/golden_relevance.json`). No LLM judge is involved.", "",
              "| questions | filter | recall@3 | recall@5 | recall@10 |", "|---|---|---|---|---|"]
    for name, group in [("all 30", labels), (f"single-product ({len(narrow)})", narrow),
                        (f"cross-catalog ({len(wide)})", wide)]:
        for label, filtered in [("none", False), ("category", True)]:
            lines.append(f"| {name} | {label} | " + " | ".join(
                f"{recall(group, k, filtered):.3f}" for k in (3, 5, 10)) + " |")
    changed = sum(infer_category(i["question"]) is not None for i in labels)
    lines += ["", f"**Negative result.** Restricting results to the category named in the question "
              f"({changed} of 30 questions) changes no recall figure, so it was not adopted. The misses are "
              "within a category (the right paddle ranks low among paddles). This was simulated by filtering "
              "the recorded top 10.", "",
              "![Bar chart: a category filter leaves cross-catalog recall unchanged](assets/retrieval_recall.svg)", "",
              "*Sources: [topk_results.json](../reports/topk_results.json) and "
              "[golden_relevance.json](../data/golden_relevance.json).*", "",
              "### Questions that need a whole category", "",
              "A superlative or list can only be answered reliably if every candidate is in context.", "",
              "| question | candidates | share in top 5 | with filter |", "|---|---|---|---|"]
    for item in labels:
        scope = item.get("exhaustive_over")
        if not scope:
            continue
        members = {pid for pid, cat in catalog.values() if scope in ("*", cat)}
        plain = {pid for pid, _ in ranked[item["question"]][:5]}
        category = infer_category(item["question"])
        kept = [pid for pid, cat in ranked[item["question"]] if category in (None, cat)][:5]
        lines.append(f"| {item['question']} | {len(members)} | {len(plain & members) / len(members):.0%} | "
                     f"{len(set(kept) & members) / len(members):.0%} |")
    lines += ["", "With 13+ paddles and 38 products, top-5 retrieval cannot see every candidate. Correct "
              "superlative answers on this set do not show the method is sound. Structured metadata "
              "queries are the appropriate fix; they were added later and are not reflected in these figures "
              "(see [EVALUATION.md](EVALUATION.md)).", ""]
    grouped_bars("retrieval_recall.svg", "Cross-catalog product recall",
                 f"{len(wide)} questions. The category filter (simulated) changes nothing.",
                 [f"recall@{k}" for k in (3, 5, 10)],
                 [("no filter", BLUE, [recall(wide, k, False) for k in (3, 5, 10)]),
                  ("category filter", ORANGE, [recall(wide, k, True) for k in (3, 5, 10)])], 1.0,
                 "Share of reference products retrieved (0 to 1)")


def cost(lines: list[str]) -> None:
    records = [json.loads(l) for l in (ROOT / "evidence/cost_log_full.jsonl").read_text().splitlines()]
    window = records[:90]  # the snapshot evidence/cost_report.txt was run on
    total = sum(r["cost_usd"] for r in window)

    def at_gpt4o(r):
        return (r["prompt_tokens"] * GPT4O[0] + r["completion_tokens"] * GPT4O[1]) / 1e6

    everything = sum(map(at_gpt4o, window))
    answers = [r for r in window if r["query_type"] in ("simple", "complex", "budget")]
    judge = sum(r["cost_usd"] for r in window if r["query_type"] == "hallucination_check")
    # A gpt-4o-only service would still run the judge, so it is on both sides.
    answers_only = sum(map(at_gpt4o, answers)) + judge
    labels = {"complex": "complex answers (gpt-4o)", "simple": "simple answers (mini)",
              "hallucination_check": "judge (mini)", "classification": "classifier (mini)"}
    by_type = {k: [r for r in window if r["query_type"] == k] for k in labels}
    lines += ["## Cost (token counts × list prices; an estimate, not an invoice)", "",
              "| call type | calls | prompt tokens | completion tokens | cost (USD) |", "|---|---|---|---|---|"]
    for key, label in labels.items():
        rows = by_type[key]
        lines.append(f"| {label} | {len(rows)} | {sum(r['prompt_tokens'] for r in rows):,} | "
                     f"{sum(r['completion_tokens'] for r in rows):,} | {sum(r['cost_usd'] for r in rows):.4f} |")
    lines += ["", f"- Logged total over 90 calls: **${total:.4f}**.",
              f"- **Routing-only saving: {1 - total / answers_only:.1%}** against a baseline of answering every "
              f"question with gpt-4o (${answers_only:.4f}). The classifier counts against routing; "
              "the judge costs the same on both sides.",
              f"- Headline figure from the starter's report: {1 - total / everything:.1%}, which also re-prices "
              "classifier and judge calls at gpt-4o and so overstates routing.",
              "- Baselines assume gpt-4o would use the same token counts. Embedding cost is not logged.",
              f"- The scripted mix was {len(by_type['simple'])} simple and {len(by_type['complex'])} complex "
              "questions; savings depend on that mix.",
              f"- Later snapshots of the same log: the dashboard screenshot shows 132 calls, the full log {len(records)}.",
              "", "![Bar chart: gpt-4o answers account for most estimated spend](assets/cost_by_call_type.svg)", "",
              "*Source: [cost_log_full.jsonl](../evidence/cost_log_full.jsonl).*", ""]
    grouped_bars("cost_by_call_type.svg", "Estimated spend by call type",
                 "First 90 logged calls. Source: evidence/cost_log_full.jsonl", list(labels.values()),
                 [("USD", BLUE, [sum(r["cost_usd"] for r in by_type[k]) for k in labels])], 0.05,
                 "Estimated cost in USD (tokens x list price)", "${:.4f}", "${:.2f}")


def latency_and_cache(lines: list[str]) -> None:
    ttft = [l.split("|") for l in (ROOT / "evidence/ttft_results.md").read_text().splitlines()
            if re.match(r"\| [^q-].*\| \d+ \|", l)]
    blocking = st.median(int(c[2]) for c in ttft)
    first = st.median(int(c[3]) for c in ttft)
    cache = (ROOT / "evidence/cache_experiment.md").read_text()
    hits = re.search(r"Paraphrase hits: (\d+/\d+)", cache).group(1)
    false = re.search(r"control hits: (\d+/\d+)", cache).group(1)
    lines += ["## Streaming latency (three questions, one trial each, gpt-4o)", "",
              f"Median blocking response {blocking:,.0f} ms; median streaming time-to-first-token {first:,.0f} ms. "
              "Indicative only. These timings call the generation functions directly: they exclude guards, "
              "cache and classifier, and predate output redaction, which holds back about one word. "
              "[Raw table](../evidence/ttft_results.md).", "",
              "## Semantic cache (one seed, six paraphrases, two controls)", "",
              f"Paraphrase hits {hits}; false hits on controls {false}. This is a demonstration, not a hit rate "
              "for real traffic. [Raw table](../evidence/cache_experiment.md).", ""]


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    lines = ["# Results and provenance", "",
             "Generated by `python scripts/analyze_evidence.py` from committed files. Do not edit by hand.", "",
             "Everything here was captured on 2026-12-07 in the course workspace with an **earlier implementation**: "
             "retrieval, caching and safety handling have changed since, and these golden-set runs have not "
             "been repeated. See [EVALUATION.md](EVALUATION.md) for what is measured on the current code. Later checks of the current code have their own reports: [groundedness judge](JUDGE_REGRESSION_INVESTIGATION.md), [injection detection](../reports/security/INJECTION_EVALUATION.md) and [trace privacy](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md). The "
             "corpus held 38 products (35 committed plus 3 ingested demos).", ""]
    for section in (evaluation, retrieval, cost, latency_and_cache):
        section(lines)
    (ROOT / "docs/RESULTS.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
