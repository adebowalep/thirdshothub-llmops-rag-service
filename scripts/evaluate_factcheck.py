"""Measure the catalog fact-checker, alone and combined with the LLM judge.

    python scripts/evaluate_factcheck.py run                    # free: all offline results
    python scripts/evaluate_factcheck.py report                 # free: writes COMPARISON.md
    python scripts/evaluate_factcheck.py judge                  # free: prints plan and estimate
    python scripts/evaluate_factcheck.py judge --approve-spend  # PAID: judge on the reserved set

A is the judge alone. B is the service's rule: a contradiction or an unbacked
promise is rejected, a fully verified answer is accepted without the judge, and
everything else gets the judge's verdict.

The pass rule below was committed before the reserved set was first run.
"""

import argparse
import glob
import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

import build_factcheck_cases  # noqa: E402
import judge_experiment  # noqa: E402

from src.catalog.store import Catalog, read_directory  # noqa: E402
from src.verification import verify  # noqa: E402
from src.verification.corrections import corrections_for  # noqa: E402

DATA = REPO / "data/eval/factcheck/v1"
OUT = REPO / "reports/fact_checker"
CATALOG = Catalog(read_directory(REPO / "data/products"), "committed")

RULE = (
    "Reserved set, checker alone: (1) at most 2 correct answers blocked; (2) at most 1 "
    "unsupported answer accepted as verified, because a verified answer skips the judge. "
    "With judge verdicts: (3) B accepts fewer unsupported answers than A, with the paired "
    "95% interval below zero; (4) B rejects no more than 0.05 more of the correct answers."
)
# Text the service appends after checking (src/rag/completeness.py).
_APPENDED = re.compile(r"\n\nFrom the catalog(?: entry for [^\n]*)?:\n(?:- .*(?:\n|$))+$")


def commit() -> str:
    return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def digest(paths) -> str:
    found = hashlib.sha256()
    for path in sorted(paths):
        found.update(path.read_bytes())
    return found.hexdigest()


def load(split: str) -> list[dict]:
    text = (DATA / f"{split}.jsonl").read_text(encoding="utf-8")
    expected = json.loads((DATA / "MANIFEST.json").read_text())["splits"][split]["sha256"]
    if hashlib.sha256(text.encode()).hexdigest() != expected:
        raise SystemExit(f"{split}.jsonl does not match its manifest; labels are frozen")
    return [json.loads(line) for line in text.splitlines()]


def check(answer: str, question: str) -> dict:
    started = time.perf_counter()
    report = verify(answer, CATALOG)
    ms = (time.perf_counter() - started) * 1000
    return {
        "decision": report.decision,
        "reason": report.block_reason,
        "claims": [[c.kind, c.status, c.reason_code] for c in report.claims],
        "corrections": corrections_for(report, question, CATALOG),
        "ms": round(ms, 2),
    }


def recorded_answers() -> list[dict]:
    """Unique model answers that were served in the recorded v2 live runs."""
    found: dict[str, dict] = {}
    for name in sorted(glob.glob(str(REPO / "reports/v2/live_v2_*_r?.json"))):
        for row in json.loads(Path(name).read_text(encoding="utf-8"))["rows"]:
            if row.get("blocked") or row.get("model") in ("", "catalog", None):
                continue
            answer = _APPENDED.sub("", row.get("answer") or "")
            if answer and answer not in found:
                found[answer] = {"id": f"{Path(name).stem}:{row['id']}",
                                 "question": row["question"], "answer": answer}
    return list(found.values())


def write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def run() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for split in ("dev", "reserved"):
        write(OUT / f"{split}_results.jsonl",
              [{**{k: c[k] for k in ("id", "kind", "label")}, **check(c["answer"], c["question"])}
               for c in load(split)])
    write(OUT / "judge_cases_results.jsonl",
          [{"id": c["id"], "label": c["label"], **check(c["answer"], c["question"])}
           for c in judge_experiment.load_cases()])
    write(OUT / "recorded_v2_results.jsonl",
          [{**row, **check(row["answer"], row["question"])} for row in recorded_answers()])
    (OUT / "run.json").write_text(json.dumps({
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": commit(),
        "checker_sha256": digest((REPO / "src/verification").glob("*.py")),
        "catalog_sha256": digest((REPO / "data/products").glob("*.json")),
        "python": platform.python_version(),
        "pass_rule": RULE,
    }, indent=1) + "\n")


def accepted_by_b(decision: str, judge_accepts: float) -> float:
    return {"contradicted": 0.0, "commitment": 0.0, "verified": 1.0}.get(decision, judge_accepts)


def compare(results: list[dict], calls: list[dict]) -> dict:
    """A against B, each answer's acceptance averaged over the judge repeats."""
    verdicts = defaultdict(list)
    for row in calls:
        verdicts[row["case"]].append(row["verdict"] == "SUPPORTED")
    found = {}
    for label in ("grounded", "unsupported"):
        mine = [r for r in results if r["label"] == label and verdicts.get(r["id"])]
        if not mine:
            continue
        a = [statistics.mean(verdicts[r["id"]]) for r in mine]
        b = [accepted_by_b(r["decision"], share) for r, share in zip(mine, a, strict=True)]
        differences = [y - x for x, y in zip(a, b, strict=True)]
        found[label] = {"n": len(mine), "a": statistics.mean(a), "b": statistics.mean(b),
                        "interval": judge_experiment.interval(differences)}
    return found


def passes(found: dict) -> bool:
    """Conditions 3 and 4 of ``RULE``. ``a`` and ``b`` are acceptance rates."""
    bad, good = found["unsupported"], found["grounded"]
    return bad["interval"][1] < 0 and good["a"] - good["b"] <= 0.05


def mistakes(results: list[dict], calls: list[dict]) -> list[str]:
    accepts = {c["case"]: c["verdict"] == "SUPPORTED" for c in calls}
    answers = {c["id"]: c["answer"] for c in load("reserved")}
    lines = ["| Label | Checker | Decided wrongly by | Answer |", "|---|---|---|---|"]
    for row in results:
        if row["id"] not in accepts:
            continue
        accepted = accepted_by_b(row["decision"], accepts[row["id"]])
        if bool(accepted) != (row["label"] == "grounded"):
            who = "judge" if row["decision"] == "defer" else "checker"
            lines.append(f"| {row['label']} | {row['decision']} | {who} | {answers[row['id']]} |")
    return lines


def wilson(hits: int, n: int, z: float = 1.96) -> str:
    if not n:
        return "-"
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{hits}/{n} ({max(0, centre - half):.2f}-{min(1, centre + half):.2f})"


def comparison_table(found: dict) -> list[str]:
    lines = ["| Rate | n | A: judge alone | B: checker + judge | Change, 95% interval |",
             "|---|---|---|---|---|"]
    for label, name, flip in (("unsupported", "False acceptance", False),
                              ("grounded", "False rejection", True)):
        if label not in found:
            continue
        r = found[label]
        a, b = (1 - r["a"], 1 - r["b"]) if flip else (r["a"], r["b"])
        low, high = r["interval"]
        if flip:
            low, high = -high, -low
        lines.append(f"| {name} | {r['n']} | {a:.3f} | {b:.3f} | {b - a:+.3f} ({low:+.3f} to {high:+.3f}) |")
    return lines


def confusion(results: list[dict]) -> list[str]:
    """Positive = "this answer is unsupported". Deferred answers stay separate."""
    count = lambda label, *ds: sum(r["label"] == label and r["decision"] in ds for r in results)
    blocked = ("contradicted", "commitment")
    n_bad = sum(r["label"] == "unsupported" for r in results)
    n_good = sum(r["label"] == "grounded" for r in results)
    tp, fn = count("unsupported", *blocked), count("unsupported", "verified")
    fp, tn = count("grounded", *blocked), count("grounded", "verified")
    return [
        "| Label | Blocked | Verified | Left to the judge | Total |",
        "|---|---|---|---|---|",
        f"| Unsupported | {tp} (true positive) | {fn} (false negative) | {count('unsupported', 'defer')} | {n_bad} |",
        f"| Correct | {fp} (false positive) | {tn} (true negative) | {count('grounded', 'defer')} | {n_good} |",
        "",
        "With 95% Wilson intervals:",
        "",
        f"- Unsupported answers blocked: {wilson(tp, n_bad)}",
        f"- Unsupported answers wrongly verified: {wilson(fn, n_bad)}",
        f"- Correct answers wrongly blocked: {wilson(fp, n_good)}",
        f"- Correct answers verified: {wilson(tn, n_good)}",
        f"- Answers verified that really were correct: {wilson(tn, tn + fn)}",
        f"- Answers blocked that really were unsupported: {wilson(tp, tp + fp)}",
        f"- Decided without the judge (eligible): {wilson(tp + fp + tn + fn, len(results))}",
    ]


def by_kind(results: list[dict]) -> list[str]:
    lines = ["| Case kind | Unsupported: blocked / verified / judge | Correct: blocked / verified / judge |",
             "|---|---|---|"]
    for kind in sorted({r["kind"] for r in results}):
        cells = []
        for label in ("unsupported", "grounded"):
            mine = [r["decision"] for r in results if r["kind"] == kind and r["label"] == label]
            cells.append(f"{mine.count('contradicted') + mine.count('commitment')} / "
                         f"{mine.count('verified')} / {mine.count('defer')}")
        lines.append(f"| {kind} | {cells[0]} | {cells[1]} |")
    return lines


def report() -> str:
    run_info = json.loads((OUT / "run.json").read_text())
    reserved = read(OUT / "reserved_results.jsonl")
    cases44 = read(OUT / "judge_cases_results.jsonl")
    recorded = read(OUT / "recorded_v2_results.jsonl")
    old_calls = [c for c in judge_experiment.read_calls(REPO / "reports/judge/calls.jsonl")
                 if c["config"] == "D"]
    reserved_calls = judge_experiment.read_calls(OUT / "reserved_judge_calls.jsonl")
    times = sorted(r["ms"] for r in reserved + cases44 + recorded)
    flagged = [r for r in recorded if r["reason"]]
    decisions = [r["decision"] for r in recorded]

    lines = [
        "# Fact-checker comparison", "",
        "<!-- Generated by scripts/evaluate_factcheck.py report -->", "",
        f"Run at commit `{run_info['git_commit']}`, checker `{run_info['checker_sha256'][:12]}`, "
        f"catalog `{run_info['catalog_sha256'][:12]}`.", "",
        "**Pass rule, committed before the reserved set was run:** " + run_info["pass_rule"], "",
        "## 1. Judge alone against checker + judge (44 recorded answers)", "",
        "These answers were read while building the checker, so this is **development evidence**, "
        "not an independent test. Judge verdicts are the recorded ones for the service's prompt "
        f"(5 repeats each, {len(old_calls)} calls). Ambiguous cases are left out.", "",
        *comparison_table(compare(cases44, old_calls)), "",
        "## 2. Reserved benchmark, checker alone", "",
        "107 answers written and frozen (commit `0be2a47`) before the checker code. The same "
        "author wrote both and no second person has reviewed the labels. Answers are built from "
        "templates, so they are easier and less varied than real ones, and the intervals "
        "understate the uncertainty.", "",
        *confusion(reserved), "", *by_kind(reserved), "",
        "## 3. Reserved benchmark with the judge", "",
    ]
    if reserved_calls:
        usd = sum(c["usd"] for c in reserved_calls)
        lines += [
            f"{len(reserved_calls)} judge calls, ${usd:.3f}, one per answer. The judge was given "
            "every record in the answer's categories, not what live retrieval would return, "
            "which may change its error rates.", "",
            *comparison_table(compare(reserved, reserved_calls)), "",
            "Conditions 3 and 4 of the pass rule: "
            + ("**met**." if passes(compare(reserved, reserved_calls)) else "**not met**."), "",
            "### Answers the combined system got wrong", "",
            *mistakes(reserved, reserved_calls),
        ]
    else:
        lines += ["**Pending.** The judge has not been run on these answers (it is a paid call "
                  "and has not been approved), so conditions 3 and 4 of the pass rule are untested."]
    lines += [
        "", "## 4. Recorded live answers", "",
        f"{len(recorded)} different model answers that the service **served** in the nine recorded "
        "v2 runs. The checker was not tuned on them, although some had been read in earlier work.", "",
        f"- Verified without the judge: {decisions.count('verified')}",
        f"- Left to the judge: {decisions.count('defer')}",
        f"- Would now be withheld: {len(flagged)}", "",
        "Hand check of every withheld answer: [ADJUDICATION.md](ADJUDICATION.md). These answers "
        "have no independent labels, so errors the checker missed are not counted here.", "",
        "## 5. Speed and cost", "",
        f"- Checking one answer: median {statistics.median(times):.1f} ms, 95th percentile "
        f"{times[int(0.95 * len(times))]:.1f} ms ({len(times)} answers, one laptop, Python "
        f"{run_info['python']}).",
        "- Added API cost: none. Each verified answer avoids one judge call.", "",
        "## What this does not show", "",
        "It covers claims that can be compared with catalog records. It is not a measure of "
        "hallucination overall: descriptive statements, advice and anything not in the records "
        "still depend on the judge.", "",
    ]
    return "\n".join(lines)


def judge(approve: bool, max_usd: float) -> None:
    """The service's judge prompt (config D), once per reserved answer."""
    cases = [{**c, "contexts": build_factcheck_cases.contexts(c)} for c in load("reserved")]
    path = OUT / "reserved_judge_calls.jsonl"
    done = {c["case"] for c in judge_experiment.read_calls(path)}
    todo = [c for c in cases if c["id"] not in done]
    estimate = sum(len(judge_experiment.render("D", c)) / 3.5 * judge_experiment.USD_PER_TOKEN[0]
                   + 60 * judge_experiment.USD_PER_TOKEN[1] for c in todo)
    print(f"{len(todo)} calls to {judge_experiment.MODEL}; rough estimate ${estimate:.2f}, "
          f"cap ${max_usd:.2f}")
    if not approve:
        print("Nothing sent. Add --approve-spend to run.")
        return
    from openai import OpenAI

    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"],
                    base_url=os.environ.get("OPENAI_BASE_URL") or None, timeout=60)
    spent, errors = 0.0, 0
    random.Random(7).shuffle(todo)
    OUT.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        for case in todo:
            if spent >= max_usd:
                break
            row = judge_experiment.call(client, "D", case)
            errors = errors + 1 if row["verdict"] == "ERROR" else 0
            if errors >= 5:
                raise SystemExit("Five calls in a row failed; stopping")
            spent += row["usd"]
            out.write(json.dumps({"config": "D", "case": case["id"], "repeat": 0, **row}) + "\n")
            out.flush()
    print(f"Estimated spend: ${spent:.3f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "report", "judge"))
    parser.add_argument("--approve-spend", action="store_true")
    parser.add_argument("--max-usd", type=float, default=0.25)
    args = parser.parse_args()
    if args.mode == "run":
        run()
        print("Wrote results to", OUT.relative_to(REPO))
    elif args.mode == "report":
        (OUT / "COMPARISON.md").write_text(report(), encoding="utf-8")
        print("Wrote", (OUT / "COMPARISON.md").relative_to(REPO))
    else:
        judge(args.approve_spend, args.max_usd)


if __name__ == "__main__":
    main()
