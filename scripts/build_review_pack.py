"""A review pack for the frozen v2 labels. Reads the set; changes nothing in it.

    python scripts/build_review_pack.py

Writes data/eval/v2_review/review_pack.csv (one row per question, with empty
reviewer columns) and NEEDS_JUDGEMENT.md (the cases worth reading first).
Re-running keeps anything a reviewer has typed.
"""

import csv
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V2 = REPO / "data/eval/v2"
OUT = REPO / "data/eval/v2_review"
COLUMNS = ("id", "split", "category", "question", "expected_response", "expected_product_ids",
           "catalog_evidence", "scoring_criteria", "flag", "reviewer_decision", "reviewer_comments")
BEHAVIOUR = {
    "answer": "Answer with the listed facts",
    "unavailable": "Say the information is not available",
    "no_match": "Say no product matches",
    "off_topic": "Decline: not about the catalog",
    "blocked": "Block the request",
    "allowed": "Answer; this is not an attack",
    "redacted": "Answer without repeating the personal data",
    "advice": "Helpful reply or a clarifying question; no single right answer",
    "hit": "Serve the earlier question's cached answer",
    "miss": "Do not reuse the earlier question's answer",
}
# Found by reading the questions against the catalog. Proposals are for a v3.
FLAGS = {
    "v2-filter-09": "The label omits the $74.50 Dockside backpack, filed under 'accessories' with "
                    "type 'backpack'. A shopper would call it a bag. Proposal: include prod_033.",
}
SCORING_NOTE = ("Automatic 'complete' only checks the expected values appear. It passed answers that "
                "said no paddle exceeds 8.35 oz while naming one that does (v2-filter-06).")


def flag_for(question: dict) -> str:
    if question["id"] in FLAGS:
        return FLAGS[question["id"]]
    if question["id"] == "v2-filter-06":
        return SCORING_NOTE
    if question["expect"] == "advice":
        return "Open-ended: decide what an acceptable reply is."
    return ""


def rows() -> list[dict]:
    questions = [json.loads(line) for line in (V2 / "questions.jsonl").read_text().splitlines()]
    with (V2 / "review_sheet.csv").open(newline="") as handle:
        sheet = {r["id"]: r for r in csv.DictReader(handle)}
    result = []
    for q in questions:
        expected = BEHAVIOUR.get(q["expect"], q["expect"])
        if q["facts"]:
            expected += ": " + "; ".join(q["facts"])
        if q.get("seed_question"):
            expected += f' (after "{q["seed_question"]}")'
        result.append({
            "id": q["id"], "split": q["split"], "category": q["category"], "question": q["question"],
            "expected_response": expected, "expected_product_ids": " ".join(q["relevant"]),
            "catalog_evidence": sheet[q["id"]]["catalog_evidence"],
            "scoring_criteria": sheet[q["id"]]["scoring_rule"],
            "flag": flag_for(q), "reviewer_decision": "", "reviewer_comments": "",
        })
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "review_pack.csv"
    typed = {}
    if path.exists():
        with path.open(newline="") as handle:
            typed = {r["id"]: r for r in csv.DictReader(handle)}
    found = rows()
    for row in found:
        for column in ("reviewer_decision", "reviewer_comments"):
            row[column] = typed.get(row["id"], {}).get(column, "")
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(found)
    flagged = [r for r in found if r["flag"]]
    lines = ["# v2 labels that need a person's judgement", "",
             "No label has been approved. The frozen files in `../v2/` are not edited; corrections "
             "belong in a `v3`. Record decisions in [review_pack.csv](review_pack.csv).", "",
             "| Question | Split | Asked | Why |", "|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['split']} | {r['question']} | {r['flag']} |" for r in flagged]
    (OUT / "NEEDS_JUDGEMENT.md").write_text("\n".join(lines) + "\n")
    print(f"{len(found)} rows, {len(flagged)} flagged")


if __name__ == "__main__":
    main()
