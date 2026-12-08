"""Demo scene: the catalog fact-checker on a wrong answer the service once served.

    python demo/fact_check_scene.py

The answer is a real gpt-4o-mini reply recorded in reports/v2, which the LLM
judge let through. The checker runs for real; no model is called now, and the
running server is not used.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from src.verification import catalog_corrections, verify  # noqa: E402

# A copy: importing the guard package would load its models. A test keeps it equal.
SAFE_FILTERED_MESSAGE = (
    "I'm not confident in an answer based on the available product information. "
    "Please rephrase or contact support."
)
RUN, QUESTION_ID = "reports/v2/live_v2_hardened_r3.json", "v2-filter-06"


def main() -> None:
    rows = json.loads((REPO / RUN).read_text(encoding="utf-8"))["rows"]
    row = next(r for r in rows if r["id"] == QUESTION_ID)
    report = verify(row["answer"])
    print(f"Recorded run: {RUN} ({row['model']}, served to the caller)")
    print(f"\n> {row['question']}\n\n{row['answer']}")
    print("\n--- catalog check ---")
    for claim in report.claims:
        print(f"{claim.status:<22} {claim.kind:<11} {claim.reason_code}")
        if claim.reason_code and claim.evidence:
            print(f"{'':<22} catalog: {claim.evidence}")
    print(f"\ndecision: {report.decision}    blocked_by: {report.block_reason}")
    if report.block_reason:
        print("\n--- what the caller now receives ---")
        print(SAFE_FILTERED_MESSAGE + catalog_corrections(report, row["question"]))


if __name__ == "__main__":
    main()
