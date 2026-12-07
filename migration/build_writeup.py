"""Copy captured evidence into WRITEUP.md between its EVIDENCE markers.

Only the text between ``<!-- EVIDENCE:key -->`` and
``<!-- /EVIDENCE:key -->`` is replaced, so hand-written analysis survives
re-runs. A block with no captured file says PENDING UDACITY EXECUTION.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PENDING = "PENDING UDACITY EXECUTION"
SOURCES: dict[str, str] = {
    **{f"d{n}": f"evidence/sections/d{n}.md" for n in (1, 2, 3, 4, 6, 7, 8, 9)},
    "topk": "reports/topk_results.md",
    "eval": "reports/eval_report.md",
    "cache": "evidence/cache_experiment.md",
    "ttft": "evidence/ttft_results.md",
    "projection": "evidence/cost_projection.md",
}


def fill(text: str, root: Path = ROOT) -> tuple[str, list[str]]:
    pending = []
    for key, relative in SOURCES.items():
        pattern = re.compile(
            rf"(<!-- EVIDENCE:{key} -->\n).*?(\n<!-- /EVIDENCE:{key} -->)", re.DOTALL
        )
        if not pattern.search(text):
            continue
        source = root / relative
        if source.exists():
            body = source.read_text().strip()
        else:
            body = f"**{PENDING}** (`{relative}` not generated yet)"
            pending.append(key)
        # A function replacement keeps backslashes in evidence literal.
        text = pattern.sub(lambda m: m.group(1) + body + m.group(2), text)
    return text, pending


def main() -> int:
    path = ROOT / "WRITEUP.md"
    text, pending = fill(path.read_text())
    path.write_text(text)
    print(f"WRITEUP.md updated. Still pending: {', '.join(pending) or 'nothing'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
