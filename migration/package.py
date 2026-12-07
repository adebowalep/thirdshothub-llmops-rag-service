"""Zip the project for transfer or submission, excluding local artifacts.

    python3 migration/package.py                      # transfer package
    python3 migration/package.py --include-cost-log   # submission (last 200 lines)
"""

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "ThirdShotHub-LLMOps-Udacity-Ready.zip"
FOLDER = "ThirdShotHub-LLMOps-Capstone"
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "WRITEUP-evidence",
}
EXCLUDED_PREFIXES = ("data/chroma/", "data/phoenix/", "data/inbox/failed/")
SECRET = re.compile(r"\b(?:sk|voc)-(?!your)[A-Za-z0-9_\-]{20,}")


def included(relative: Path) -> bool:
    posix = relative.as_posix()
    name = relative.name
    if EXCLUDED_DIRS & set(relative.parts):
        return False
    if posix.startswith(EXCLUDED_PREFIXES):
        return False
    if name.startswith(".env") and name != ".env.example":
        return False
    if name in {".DS_Store", "WRITEUP-draft.md", "cost_log.jsonl"}:
        return False
    if posix.startswith("data/inbox/") and name != ".gitkeep":
        return False
    return not name.endswith((".pyc", ".log", ".zip", ".sqlite", ".db"))


def build(destination: Path, *, include_cost_log: bool = False) -> list[str]:
    files = [p for p in sorted(ROOT.rglob("*")) if p.is_file() and included(p.relative_to(ROOT))]
    leaks = [str(p.relative_to(ROOT)) for p in files if SECRET.search(p.read_text(errors="ignore"))]
    if leaks:
        raise SystemExit(f"Refusing to package: possible API key in {leaks}")
    names = []
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            name = f"{FOLDER}/{path.relative_to(ROOT).as_posix()}"
            archive.write(path, name)
            names.append(name)
        log = ROOT / "data/cost_log.jsonl"
        if include_cost_log and log.exists():
            name = f"{FOLDER}/data/cost_log.jsonl"
            archive.writestr(name, "\n".join(log.read_text().splitlines()[-200:]) + "\n")
            names.append(name)
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT.parent / NAME)
    parser.add_argument("--include-cost-log", action="store_true")
    args = parser.parse_args(argv)
    names = build(args.output, include_cost_log=args.include_cost_log)
    print(f"{args.output}: {len(names)} files, {args.output.stat().st_size / 1024:.0f} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
