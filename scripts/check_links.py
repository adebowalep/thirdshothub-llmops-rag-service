"""Fail if a relative link or image in a Markdown file points nowhere.

External URLs are not fetched, so the check needs no network.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)|<img[^>]+src=\"([^\"]+)\"")


def broken() -> list[str]:
    missing = []
    for path in sorted(ROOT.rglob("*.md")):
        relative = path.relative_to(ROOT).as_posix()
        # Skipped: the unmodified course brief and template, and evidence
        # fragments whose links are written to resolve from WRITEUP.md.
        if {".venv", ".git", "node_modules"} & set(path.parts) or relative.startswith(
            ("INSTRUCTIONS.md", "WRITEUP.template.md", "evidence/sections/")
        ):
            continue
        text = re.sub(r"```.*?```", "", path.read_text(), flags=re.DOTALL)
        for match in LINK.finditer(text):
            target = (match.group(1) or match.group(2)).split("#")[0]
            if not target or re.match(r"[a-z][a-z+.-]*:", target):
                continue
            if not (path.parent / target).exists():
                missing.append(f"{path.relative_to(ROOT)}: {target}")
    return missing


if __name__ == "__main__":
    problems = broken()
    print("\n".join(problems) or "All relative links resolve.")
    sys.exit(1 if problems else 0)
