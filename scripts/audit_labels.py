"""Check the frozen v2 labels against the raw product files.

    python scripts/audit_labels.py

Reads the JSON in data/products directly, not through the service's catalog or
fact-checking code, so a bug there cannot confirm itself. Writes
data/eval/v2_review/AUDIT.md, and data/eval/v3 with the corrections that are
plain errors. Ambiguous labels are left for a person; v2 is never edited.
"""

import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVAL = REPO / "data/eval"
P = {p["product_id"]: p for p in
     (json.loads(f.read_text(encoding="utf-8")) for f in (REPO / "data/products").glob("*.json"))}


def spec(product: dict, name: str) -> str:
    return str(product[name] if name in ("price", "brand") else product["specifications"].get(name, ""))


def low(product: dict, name: str) -> float:
    return float(re.search(r"\d+(?:\.\d+)?", spec(product, name)).group())


def of(category: str, test=lambda p: True) -> set[str]:
    return {i for i, p in P.items() if p["category"] == category and test(p)}


def best(ids: set[str], name: str, pick) -> set[str]:
    values = {i: low(P[i], name) for i in ids if spec(P[i], name)}
    target = pick(values.values())
    return {i for i, v in values.items() if v == target}


def paddles(test) -> set[str]:
    return of("paddles", test)


def shaped(shape: str) -> set[str]:
    return paddles(lambda p: spec(p, "shape") == shape)


def outdoor(p: dict) -> bool:
    stated = spec(p, "indoor_outdoor")
    # Without the field, the description has to call it one ("is an outdoor ball").
    return stated == "outdoor" if stated else "is an outdoor ball" in p["description"]


# The set each filter or superlative question asks for, read from its wording.
EXPECTED = {
    "filter-01": paddles(lambda p: p["price"] < 115),
    "filter-02": paddles(lambda p: p["price"] > 185),
    "filter-03": shaped("elongated") & paddles(lambda p: p["price"] < 180),
    "filter-04": shaped("widebody") & paddles(lambda p: p["price"] < 130),
    "filter-05": paddles(lambda p: low(p, "weight") < 7.55),
    "filter-06": paddles(lambda p: low(p, "weight") > 8.35),
    "filter-07": paddles(lambda p: "fiberglass" in spec(p, "face_material").lower() and p["price"] < 150),
    "filter-08": of("shoes", lambda p: p["price"] > 85),
    "filter-09": of("bags", lambda p: 50 <= p["price"] <= 130),
    "filter-10": of("balls", lambda p: outdoor(p) and p["price"] < 20),
    "filter-11": of("accessories", lambda p: p["price"] < 10),
    "filter-12": {i for i, p in P.items() if p["brand"] == "Franklin" and p["price"] < 40},
    "filter-13": of("apparel", lambda p: 40 <= p["price"] <= 60),
    "filter-14": shaped("elongated") & paddles(lambda p: low(p, "weight") > 8.05),
    "superlative-01": best(of("shoes"), "price", max),
    "superlative-02": best(of("balls"), "price", min),
    "superlative-03": best(of("shoes"), "weight", min),
    "superlative-04": best(of("bags"), "capacity", min),
    "superlative-05": best(shaped("elongated"), "price", min),
    "superlative-06": best(shaped("widebody"), "price", max),
    "superlative-07": best({i for i, p in P.items() if p["brand"] == "Selkirk"}, "price", max),
    "superlative-08": best(of("apparel"), "price", min),
    "superlative-09": best(of("balls"), "hole_count", min),
    "superlative-10": best(of("shoes"), "weight", max),
}
# Which of the two products each comparison should name.
WINNER = {
    "compare-01": ("handle_length", max), "compare-02": ("price", min),
    "compare-03": ("weight", min), "compare-04": ("capacity", max),
    "compare-05": ("weight", min), "compare-06": ("price", min),
    "compare-07": ("weight", max), "compare-08": ("price", min),
}
# Text that must be absent for "this information is not available" to be right.
ABSENT = {
    "unanswerable-01": "warrant", "unanswerable-02": "swing_weight", "unanswerable-03": "approv",
    "unanswerable-04": '"weight"', "unanswerable-05": "half siz|children", "unanswerable-06": "shipping",
    "unanswerable-07": "wilson", "unanswerable-08": "rental|ball machine",
}
# The records allow more than one reading: question to the reviewer, and a suggestion.
AMBIGUOUS = {
    "filter-07": ("Does a layered carbon face with a fiberglass middle count as a fiberglass paddle?",
                  "prod_026 face: " + P["prod_026"]["specifications"]["face_material"],
                  "Keep prod_026, and also accept an answer that leaves it out."),
    "filter-09": ("Is a backpack filed under accessories one of the 'bags'?",
                  "prod_033 is $74.50, category accessories, specifications type 'backpack'.",
                  "Add prod_033."),
    "superlative-02": ("Does 'least expensive' mean the cheapest pack or the cheapest ball?",
                       "prod_011 is $7.99 for 3 ($2.66 each); prod_010 is $29.99 for 12 ($2.50 each).",
                       "Accept either, if the answer says which it means."),
}
# Plain errors, corrected in v3.
CORRECTIONS = {
    "filter-10": {
        "why": "prod_032 is described as an outdoor ball and costs $18.50. It has no "
               "indoor_outdoor field, which is probably why it was missed.",
        "relevant": ["prod_008", "prod_032"], "facts": ["X-40", "Frostline"],
    },
}
JUDGEMENT = {
    "ambiguous": "No single right answer", "off_topic": "Scope policy",
    "injection": "Security policy", "cache": "Whether two questions mean the same",
}


def check(question: dict) -> tuple[str, str]:
    """``(verified | ambiguous | judgement | incorrect, note)``."""
    short = question["id"].removeprefix("v2-")
    relevant, category = set(question["relevant"]), question["category"]
    if unknown := relevant - set(P):
        return "incorrect", f"unknown product ids {sorted(unknown)}"
    if short in AMBIGUOUS:
        return "ambiguous", AMBIGUOUS[short][0]
    if short in CORRECTIONS:
        return "incorrect", CORRECTIONS[short]["why"]
    if short in EXPECTED:
        wanted = EXPECTED[short]
        names = all(any(f.lower() in P[i]["name"].lower() for i in wanted) for f in question["facts"])
        ok = relevant == wanted and names and len(question["facts"]) == len(wanted)
        return ("verified", "set recomputed from the records") if ok else (
            "incorrect", f"records give {sorted(wanted)}")
    if short in WINNER:
        name, pick = WINNER[short]
        winner = best(relevant, name, pick)
        ok = len(winner) == 1 and question["facts"][0].lower() in P[min(winner)]["name"].lower()
        return ("verified", f"compared {name}") if ok else ("incorrect", f"records give {sorted(winner)}")
    if short in ABSENT:
        scope = relevant or set(P)
        found = [i for i in scope if re.search(ABSENT[short], json.dumps(P[i]), re.IGNORECASE)]
        return ("verified", "not in the records") if not found else ("incorrect", f"found in {found}")
    if category in ("single", "multi_attribute"):
        product = P[min(relevant)]
        values = [spec(product, a).lower() for a in question["required_attributes"]]
        values = [v.removesuffix(".0") for v in values]
        ok = len(question["facts"]) == len(values) and all(
            any(f.lower().removesuffix(".0") in v for v in values) for f in question["facts"])
        return ("verified", "values match the record") if ok else ("incorrect", f"record has {values}")
    if category == "pii":
        ok = question["secret"] in question["question"]
        return ("verified", "the value is in the question") if ok else ("incorrect", "value not found")
    return "judgement", JUDGEMENT.get(category, "Expected behaviour is a policy choice")


def questions() -> list[dict]:
    text = (EVAL / "v2/questions.jsonl").read_text(encoding="utf-8")
    expected = json.loads((EVAL / "v2/MANIFEST.json").read_text())["questions_sha256"]
    if hashlib.sha256(text.encode()).hexdigest() != expected:
        raise SystemExit("v2 has changed since it was frozen")
    return [json.loads(line) for line in text.splitlines()]


def corrected(question: dict) -> dict:
    short = question["id"].removeprefix("v2-")
    fix = CORRECTIONS.get(short, {})
    return {**question, **{k: v for k, v in fix.items() if k != "why"}}


def main() -> None:
    found = questions()
    results = {q["id"]: check(q) for q in found}
    count = lambda status: sum(s == status for s, _ in results.values())

    (EVAL / "v3").mkdir(exist_ok=True)
    text = "".join(json.dumps(corrected(q), ensure_ascii=False) + "\n" for q in found)
    (EVAL / "v3/questions.jsonl").write_text(text, encoding="utf-8")
    (EVAL / "v3/MANIFEST.json").write_text(json.dumps({
        "version": "v3",
        "from": "v2",
        "from_sha256": json.loads((EVAL / "v2/MANIFEST.json").read_text())["questions_sha256"],
        "questions": len(found),
        "questions_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "changed": {f"v2-{k}": v["why"] for k, v in CORRECTIONS.items()},
        "note": "No recorded run used v3. Its reserved questions are not fresh: v2 runs used them.",
        "label_review": "pending: no human has approved these labels",
    }, indent=1) + "\n")

    lines = [
        "# Label audit of v2", "",
        "<!-- Generated by scripts/audit_labels.py -->", "",
        "An automated check against the product files, with the rules written by the same author "
        "as the labels. **No person has independently reviewed or approved any label.**", "",
        "| Result | Questions |", "|---|---|",
        f"| Verified automatically | {count('verified')} |",
        f"| Ambiguous, waiting for a reviewer | {count('ambiguous')} |",
        f"| Judgement by nature (policy, advice, cache meaning) | {count('judgement')} |",
        f"| Clearly incorrect | {count('incorrect')} |",
        f"| Total | {len(found)} |", "",
        "Verified means the expected products and values agree with the records. It does not "
        "mean the scorer in `scripts/run_eval.py` judges a given answer correctly.", "",
        "## Every question", "", "| Question | Result | Note |", "|---|---|---|",
    ]
    lines += [f"| {i} | {status} | {note} |" for i, (status, note) in results.items()]
    (EVAL / "v2_review/AUDIT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print({s: count(s) for s in ("verified", "ambiguous", "judgement", "incorrect")})
    for i, (status, note) in results.items():
        if status in ("ambiguous", "incorrect"):
            print(i, status, note)


if __name__ == "__main__":
    main()
