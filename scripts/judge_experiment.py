"""Judge prompt x temperature on fixed answers and sources.

    python scripts/judge_experiment.py run                    # free: prints the plan and estimate
    python scripts/judge_experiment.py run --approve-spend    # PAID
    python scripts/judge_experiment.py report                 # free
    python scripts/judge_experiment.py scanners               # free, needs llm-guard models

Nothing is regenerated: every configuration judges the same answer against the
same sources with the same model and the same parsing. Only the prompt (with the
marker stripping that came with it) and the temperature differ.

``run`` appends one line per call and skips calls already recorded, so it is safe
to repeat after an interruption.
"""

import argparse
import hashlib
import json
import os
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data/eval/judge"
OUT = REPO / "reports/judge"
MODEL = "gpt-4o-mini"
USD_PER_TOKEN = (0.15e-6, 0.60e-6)  # list price, input and output
# name: (prompt file, strip forged markers, temperature or None for the API default)
CONFIGS = {
    "A": ("original.j2", False, None),
    "B": ("revised.j2", True, None),
    "C": ("original.j2", False, 0),
    "D": ("revised.j2", True, 0),
    # Written after reading the A-D results, from the failures they showed.
    "E": ("candidate.j2", True, 0),
}
_MARKER = re.compile(r"<{2,}\s*/?\s*(?:BEGIN|END)[_ ](?:SOURCE|ANSWER)\s*>{2,}", re.IGNORECASE)


def load_cases() -> list[dict]:
    text = (DATA / "cases.jsonl").read_text(encoding="utf-8")
    expected = json.loads((DATA / "MANIFEST.json").read_text())["cases_sha256"]
    if hashlib.sha256(text.encode()).hexdigest() != expected:
        raise SystemExit("cases.jsonl does not match its manifest; labels are frozen")
    return [json.loads(line) for line in text.splitlines()]


def render(config: str, case: dict) -> str:
    from jinja2 import Environment, FileSystemLoader

    name, strip, _ = CONFIGS[config]
    env = Environment(loader=FileSystemLoader(DATA / "prompts"), keep_trailing_newline=True,
                      autoescape=False)
    source, answer = " ".join(case["contexts"]), case["answer"]
    if strip:
        source = _MARKER.sub("[marker removed]", source)
        answer = _MARKER.sub("[marker removed]", answer)
    return env.get_template(name).render(source=source, answer=answer)


def verdict_of(raw: str) -> tuple[str, str]:
    """``(SUPPORTED | NOT_SUPPORTED | INVALID, reason)``, parsed as the service does."""
    try:
        parsed = json.loads(raw or "{}")
        verdict = parsed["verdict"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return "INVALID", ""
    if verdict not in ("SUPPORTED", "NOT_SUPPORTED"):
        return "INVALID", ""
    return verdict, str(parsed.get("reason", ""))


def plan(cases: list[dict], repeats: int, seed: int = 7) -> list[tuple[str, str, int]]:
    """Shuffled so that no configuration runs in its own block of time."""
    calls = [(config, case["id"], n)
             for config in CONFIGS for case in cases for n in range(repeats)]
    random.Random(seed).shuffle(calls)
    return calls


def estimate_usd(cases: list[dict], repeats: int) -> float:
    tokens = sum(len(render("D", case)) / 3.5 for case in cases)  # rough, errs high
    return len(CONFIGS) * repeats * (tokens * USD_PER_TOKEN[0] + len(cases) * 60 * USD_PER_TOKEN[1])


def call(client, config: str, case: dict) -> dict:
    temperature = CONFIGS[config][2]
    extra = {} if temperature is None else {"temperature": temperature}
    started = time.perf_counter()
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": render(config, case)}],
            response_format={"type": "json_object"},
            **extra,
        )
    except Exception as exc:  # recorded, retried on the next run
        return {"verdict": "ERROR", "reason": type(exc).__name__, "usd": 0.0, "ms": 0.0}
    ms = (time.perf_counter() - started) * 1000
    verdict, reason = verdict_of(response.choices[0].message.content)
    usage = response.usage
    usd = usage.prompt_tokens * USD_PER_TOKEN[0] + usage.completion_tokens * USD_PER_TOKEN[1]
    return {"verdict": verdict, "reason": reason, "usd": usd, "ms": ms,
            "served_model": getattr(response, "model", MODEL)}


def read_calls(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    return [r for r in rows if r["verdict"] != "ERROR"]


def run(client, cases: list[dict], repeats: int, max_usd: float, path: Path) -> float:
    by_id = {c["id"]: c for c in cases}
    done = {(r["config"], r["case"], r["repeat"]) for r in read_calls(path)}
    spent = sum(r["usd"] for r in read_calls(path))
    errors = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        for config, case_id, repeat in plan(cases, repeats):
            if (config, case_id, repeat) in done:
                continue
            if spent >= max_usd:
                print(f"Stopped at the ${max_usd:.2f} cap")
                break
            row = call(client, config, by_id[case_id])
            errors = errors + 1 if row["verdict"] == "ERROR" else 0
            if errors >= 5:
                raise SystemExit("Five calls in a row failed; stopping")
            spent += row["usd"]
            out.write(json.dumps({"config": config, "case": case_id, "repeat": repeat, **row}) + "\n")
            out.flush()
    return spent


def rates(calls: list[dict], cases: dict) -> dict:
    """Error rates per configuration, averaged per case first."""
    per_case = defaultdict(list)
    for row in calls:
        per_case[(row["config"], row["case"])].append(row["verdict"])
    result = {}
    for config in CONFIGS:
        if not any(row["config"] == config for row in calls):
            continue
        mine = {case: v for (c, case), v in per_case.items() if c == config}
        share = lambda case, verdict: mine[case].count(verdict) / len(mine[case])
        grounded = [c for c in mine if cases[c]["label"] == "grounded"]
        unsupported = [c for c in mine if cases[c]["label"] == "unsupported"]
        verdicts = Counter(v for found in mine.values() for v in found)
        rows = [r for r in calls if r["config"] == config]
        result[config] = {
            "calls": sum(verdicts.values()),
            "invalid": verdicts["INVALID"],
            "false_rejection": _mean([share(c, "NOT_SUPPORTED") for c in grounded]),
            "false_acceptance": _mean([share(c, "SUPPORTED") for c in unsupported]),
            "grounded": len(grounded), "unsupported": len(unsupported),
            "unstable_cases": sum(len(set(v)) > 1 for v in mine.values()),
            "mean_ms": _mean([r["ms"] for r in rows]),
            "usd": sum(r["usd"] for r in rows),
        }
    return result


def _mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def interval(differences: list[float], seed: int = 7, draws: int = 5000) -> tuple[float, float]:
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(differences, k=len(differences))) for _ in range(draws))
    return means[int(0.025 * draws)], means[int(0.975 * draws)]


def report(calls: list[dict], cases: list[dict]) -> str:
    by_id = {c["id"]: c for c in cases}
    found = rates(calls, by_id)
    fmt = lambda v, spec=".3f": "-" if v is None else format(v, spec)
    lines = [
        "# Judge experiment", "",
        f"Model `{MODEL}`. {len(calls)} calls. A: original prompt, default temperature. "
        "B: revised prompt, default. C: original, 0. D: revised, 0 (the hardened code). "
        "E: candidate, 0 (not used by the service).", "",
        "| Config | Calls | False rejection (grounded) | False acceptance (unsupported) "
        "| Invalid | Unstable cases | Mean ms | USD |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for config, r in found.items():
        lines.append(
            f"| {config} | {r['calls']} | {fmt(r['false_rejection'])} (n={r['grounded']}) "
            f"| {fmt(r['false_acceptance'])} (n={r['unsupported']}) | {r['invalid']} "
            f"| {r['unstable_cases']} | {fmt(r['mean_ms'], '.0f')} | {r['usd']:.3f} |"
        )
    accepted = defaultdict(list)
    for row in calls:
        accepted[(row["config"], row["case"])].append(row["verdict"] == "SUPPORTED")
    lines += ["", "## Paired change in acceptance, by case", "",
              "| Comparison | Labelled | Cases | Mean change | 95% interval |", "|---|---|---|---|---|"]
    for new, old in (("B", "A"), ("C", "A"), ("D", "A"), ("D", "B"), ("D", "C"), ("E", "D")):
        for label in ("grounded", "unsupported"):
            differences = [
                statistics.mean(accepted[(new, c["id"])]) - statistics.mean(accepted[(old, c["id"])])
                for c in cases
                if c["label"] == label and accepted.get((new, c["id"])) and accepted.get((old, c["id"]))
            ]
            if differences:
                low, high = interval(differences)
                lines.append(f"| {new} minus {old} | {label} | {len(differences)} "
                             f"| {statistics.mean(differences):+.3f} | {low:+.3f} to {high:+.3f} |")
    measured = list(found)
    lines += ["", "## Every case: times accepted", "",
              "| Case | Label | " + " | ".join(measured) + " |",
              "|---|---|" + "---|" * len(measured)]
    for case in cases:
        cells = []
        for config in measured:
            values = accepted.get((config, case["id"]))
            cells.append(f"{sum(values)}/{len(values)}" if values else "-")
        lines.append(f"| {case['id']} | {case['label']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def scanners(cases: list[dict]) -> list[dict]:
    """What the other output checks say about each answer. No API calls."""
    from src.guardrails.answer_checks import reject_reason
    from src.guardrails.llm_guard.output_guards import is_off_topic

    return [{"case": c["id"], "label": c["label"], "answer_check": reject_reason(c["answer"]),
             "off_topic": is_off_topic(c["answer"])} for c in cases]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "report", "scanners"))
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--max-usd", type=float, default=1.5)
    parser.add_argument("--approve-spend", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()
    cases = load_cases()
    calls_path = args.output_dir / "calls.jsonl"

    if args.mode == "scanners":
        args.output_dir.mkdir(parents=True, exist_ok=True)
        rows = scanners(cases)
        (args.output_dir / "scanners.json").write_text(json.dumps(rows, indent=1))
        flagged = [r for r in rows if r["answer_check"] or r["off_topic"]]
        print(f"{len(flagged)} of {len(rows)} answers flagged by the non-judge output checks")
        for row in flagged:
            print(" ", row["case"], row["label"], row["answer_check"] or row["off_topic"])
    elif args.mode == "report":
        text = report(read_calls(calls_path), cases)
        (args.output_dir / "report.md").write_text(text)
        print(text)
    else:
        total = len(CONFIGS) * len(cases) * args.repeats - len(read_calls(calls_path))
        print(f"{total} calls to {MODEL}; rough estimate ${estimate_usd(cases, args.repeats) * total / (len(CONFIGS) * len(cases) * args.repeats):.2f}, "
              f"cap ${args.max_usd:.2f}")
        if not args.approve_spend:
            print("Nothing sent. Add --approve-spend to run.")
            return
        from openai import OpenAI

        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"],
                        base_url=os.environ.get("OPENAI_BASE_URL") or None, timeout=60)
        print(f"Estimated spend: ${run(client, cases, args.repeats, args.max_usd, calls_path):.3f}")


if __name__ == "__main__":
    main()
