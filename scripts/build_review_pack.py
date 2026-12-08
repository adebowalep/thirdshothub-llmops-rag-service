"""A review pack for the frozen v2 labels. Reads the set; changes nothing in it.

    python scripts/build_review_pack.py

Writes data/eval/v2_review/review_pack.csv (one row per question, with empty
reviewer columns) and NEEDS_JUDGEMENT.md (a short checklist). Re-running keeps
what is typed in the CSV; the checklist is regenerated, so record decisions in
the CSV.
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit_labels as audit  # noqa: E402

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

def flag_for(question: dict) -> str:
    """Why a person should look at this label. Says nothing about the app's answers."""
    short = question["id"].removeprefix("v2-")
    if short in audit.AMBIGUOUS:
        why, evidence, suggestion = audit.AMBIGUOUS[short]
        return f"{why} {evidence} Suggestion: {suggestion}"
    if short in audit.CORRECTIONS:
        return f"Appears wrong. {audit.CORRECTIONS[short]['why']} Corrected in v3."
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


def checklist(found: list[dict]) -> str:
    """The short list for a human reviewer, with a blank decision for each."""
    by_id = {r["id"].removeprefix("v2-"): r for r in found}
    lines = [
        "# Label review checklist (v2)", "",
        "**Status: pending. No person has reviewed or approved any label.** Do not look at the "
        "service's answers before deciding. The frozen files in `../v2/` are never edited; "
        "record each decision in [review_pack.csv](review_pack.csv), which survives regeneration. "
        "What was checked automatically is in "
        "[AUDIT.md](AUDIT.md).", "",
        "Reviewer: ______    Date: ______", "",
        "## Decide these first", "",
    ]
    for short, (why, evidence, suggestion) in audit.AMBIGUOUS.items():
        row = by_id[short]
        lines += [
            f"### v2-{short}", "",
            f"- Question: {row['question']}",
            f"- Current expected answer: {row['expected_response']}",
            f"- Catalog evidence: {evidence}",
            f"- Why it is uncertain: {why}",
            f"- Suggestion: {suggestion}",
            "- [ ] Reviewer decision: ______", "",
        ]
    for short, fix in audit.CORRECTIONS.items():
        row = by_id[short]
        lines += [
            f"### v2-{short} (looks wrong)", "",
            f"- Question: {row['question']}",
            f"- Current expected answer: {row['expected_response']}",
            f"- Catalog evidence: {fix['why']}",
            f"- Correction made in `../v3/`: expect {', '.join(fix['facts'])}",
            "- [ ] Reviewer agrees: ______", "",
        ]
    lines += ["## Open-ended: write what an acceptable reply must and must not do", "",
              "| Question | Asked | Reviewer decision |", "|---|---|---|"]
    lines += [f"| {r['id']} | {r['question']} | |" for r in found if r["category"] == "ambiguous"]
    lines += [
        "", "## Then spot-check", "",
        "- [ ] Off-topic, injection and PII rows in [review_pack.csv](review_pack.csv): is the "
        "expected behaviour the policy you want?",
        "- [ ] Cache rows: does each `hit` pair mean the same thing, and each `miss` pair not?",
        "- [ ] Ten verified rows of your choice, against the product files.", "",
    ]
    return "\n".join(lines)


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
    (OUT / "NEEDS_JUDGEMENT.md").write_text(checklist(found), encoding="utf-8")
    print(f"{len(found)} rows, {len(flagged)} flagged")


if __name__ == "__main__":
    main()
