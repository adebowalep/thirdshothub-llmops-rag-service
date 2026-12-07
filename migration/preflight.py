"""Pre-submission checks. Standard library only; makes no API calls.

PASS    verified by this run
FAIL    a defect to fix
PENDING needs live execution in the Udacity workspace

    make preflight                      # exit 1 on any FAIL
    uv run python migration/preflight.py --strict    # also fail on PENDING
    python3 migration/preflight.py --only secrets products
"""

import argparse
import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", "chroma", "phoenix", "node_modules"}
SECRET = re.compile(r"\b(?:sk|voc)-(?!your)[A-Za-z0-9_\-]{20,}")
REQUIRED_FILES = [
    "README.md", "INSTRUCTIONS.md", "WRITEUP.md", "Makefile", "pyproject.toml", "uv.lock",
    ".env.example", ".gitignore", "docs/STARTER_AUDIT.md", "docs/RUBRIC_COMPLIANCE.md",
    "migration/UDACITY_RUNBOOK.md", "migration/collect_evidence.py", "migration/build_writeup.py",
    "migration/package.py", "scripts/eval_report.py", "scripts/cost_report.py",
    "scripts/show_traces.py", "src/gateway/app.py", "src/ingestion/watcher.py",
    "data/golden_test_set.csv",
]
REQUIRED_TESTS = [
    "tests/integration/test_schema_completeness.py", "tests/capstone/test_catalog.py",
    "tests/capstone/test_guardrail_additions.py", "tests/capstone/test_routing_and_cost.py",
    "tests/capstone/test_ingestion_and_cache.py", "tests/capstone/test_reporting.py",
    "tests/capstone/test_tracing_and_tooling.py",
]
EVIDENCE = {
    "D1 retrieval": "evidence/sections/d1.md", "D2 structured output": "evidence/sections/d2.md",
    "D2 top_k sweep": "reports/topk_results.md", "D3 routing": "evidence/sections/d3.md",
    "D4 ingestion": "evidence/sections/d4.md", "D5 evaluation": "reports/eval_report.md",
    "D6 guardrails": "evidence/sections/d6.md", "D7 traces": "evidence/sections/d7.md",
    "D8 cost": "evidence/sections/d8.md", "D8 dashboard screenshot": "evidence/cost_dashboard.png",
    "D9 test/verify output": "evidence/sections/d9.md",
}

results: list[tuple[str, str]] = []


def report(status: str, message: str) -> None:
    results.append((status, message))
    print(f"[{status:7}] {message}")


def project_files():
    for path in ROOT.rglob("*"):
        if path.is_file() and not SKIP_DIRS & set(path.relative_to(ROOT).parts[:-1]):
            yield path


def git(*args: str) -> str | None:
    if not shutil.which("git"):
        return None
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def required_fields() -> set[str]:
    """Read REQUIRED_FIELDS from the watcher without importing it."""
    tree = ast.parse((ROOT / "src/ingestion/watcher.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "REQUIRED_FIELDS":
            return ast.literal_eval(node.value)
    raise RuntimeError("REQUIRED_FIELDS not found")


def check_files() -> None:
    missing = [f for f in REQUIRED_FILES + REQUIRED_TESTS if not (ROOT / f).exists()]
    report("FAIL" if missing else "PASS", f"required files and tests{': missing ' + str(missing) if missing else ''}")
    runbook = ROOT / "migration/UDACITY_RUNBOOK.md"
    if runbook.exists():
        text = runbook.read_text()
        gaps = [s for s in "ABCDEFGHIJKL" if f"## Stage {s}" not in text]
        report("FAIL" if gaps else "PASS", f"runbook stages A-L{': missing ' + str(gaps) if gaps else ''}")


def check_config() -> None:
    for tool in ("uv", "git", "make"):
        report("PASS" if shutil.which(tool) else "PENDING", f"tool available: {tool}")
    env = ROOT / ".env"
    if not env.exists():
        report("PENDING", ".env not created (cp .env.example .env)")
        return
    values = dict(
        line.split("=", 1) for line in env.read_text().splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    key = values.get("OPENAI_API_KEY", "")
    # Only report whether it looks set; never print it.
    report("PASS" if key and "your-" not in key else "PENDING", "OPENAI_API_KEY is set in .env")


def check_products() -> None:
    fields, ids, problems, added = required_fields(), [], [], 0
    for path in sorted((ROOT / "data/products").glob("*.json")):
        try:
            product = json.loads(path.read_text())
        except ValueError as exc:
            problems.append(f"{path.name}: {exc}")
            continue
        if fields - set(product):
            problems.append(f"{path.name}: missing {sorted(fields - set(product))}")
            continue
        if not isinstance(product["price"], (int, float)) or product["price"] <= 0:
            problems.append(f"{path.name}: bad price")
        ids.append(product["product_id"])
        added += product["brand"] == "ThirdShot Labs"
    if len(ids) != len(set(ids)):
        problems.append("duplicate product_id")
    report("FAIL" if problems else "PASS", f"product schema ({len(ids)} files){': ' + str(problems) if problems else ''}")
    report("PASS" if added >= 5 else "FAIL", f"new products added: {added} (need 5)")


def check_secrets() -> None:
    hits = []
    for path in project_files():
        if path.name == ".env" or path.suffix in {".png", ".jpg", ".zip", ".pyc"}:
            continue
        if SECRET.search(path.read_text(errors="ignore")):
            hits.append(str(path.relative_to(ROOT)))
    report("FAIL" if hits else "PASS", f"no API keys in project files{': ' + str(hits) if hits else ''}")
    tracked = git("ls-files", ".env", ".env.local")
    if tracked is None:
        report("PENDING", "git repository not initialised; cannot check tracked files")
    else:
        report("FAIL" if tracked else "PASS", ".env is not tracked by git")


def check_writeup() -> None:
    path = ROOT / "WRITEUP.md"
    if not path.exists():
        report("FAIL", "WRITEUP.md missing")
        return
    text = path.read_text()
    numbers = [int(n) for n in re.findall(r"^## Deliverable (\d+)", text, re.MULTILINE)]
    report("PASS" if numbers == list(range(1, 10)) else "FAIL", f"WRITEUP sections 1-9 in order (found {numbers})")
    pending = text.count("PENDING UDACITY EXECUTION")
    report("PENDING" if pending else "PASS", f"WRITEUP pending markers: {pending}")


def check_git() -> None:
    branch, sha = git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "--short", "HEAD")
    report("PASS" if sha else "PENDING", f"git branch/commit: {branch}@{sha}" if sha else "no commit yet")


def check_evidence() -> None:
    for label, relative in EVIDENCE.items():
        report("PASS" if (ROOT / relative).exists() else "PENDING", f"evidence {label}: {relative}")
    summary = ROOT / "evidence/summary.json"
    if summary.exists():
        for name, item in json.loads(summary.read_text()).items():
            status = {"PASS": "PASS", "FAIL": "FAIL"}.get(item["status"], "PENDING")
            report(status, f"live check {name}: {item['status']} ({item['detail']})")
    tests = ROOT / "evidence/test_results.txt"
    if tests.exists():
        counts = re.findall(r"(\d+) passed", tests.read_text())
        passed = int(counts[-1]) if counts else 0
        report("PASS" if passed >= 195 else "FAIL", f"make test: {passed} passed (need 195)")
    verify = ROOT / "evidence/verify_results.txt"
    if verify.exists():
        ok = re.search(r"Automated: \d+ passed, 0 failed", verify.read_text())
        report("PASS" if ok else "FAIL", "make verify: 0 failed")
    log = ROOT / "data/cost_log.jsonl"
    if not log.exists():  # fresh clone: use the committed snapshot
        log = ROOT / "evidence/cost_log_full.jsonl"
    count = len([l for l in log.read_text().splitlines() if l.strip()]) if log.exists() else 0
    report("PASS" if count >= 50 else "PENDING", f"cost log entries: {count} (need 50)")


CHECKS = {
    "files": check_files, "config": check_config, "products": check_products,
    "secrets": check_secrets, "writeup": check_writeup, "git": check_git, "evidence": check_evidence,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", choices=list(CHECKS))
    parser.add_argument("--strict", action="store_true", help="Treat PENDING as failure.")
    args = parser.parse_args(argv)
    results.clear()
    for name in args.only or CHECKS:
        CHECKS[name]()
    counts = {s: sum(1 for r, _ in results if r == s) for s in ("PASS", "FAIL", "PENDING")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['PENDING']} pending")
    if counts["PENDING"]:
        print("Rubric compliance is NOT established until pending items have real evidence.")
    return 1 if counts["FAIL"] or (args.strict and counts["PENDING"]) else 0


if __name__ == "__main__":
    sys.exit(main())
