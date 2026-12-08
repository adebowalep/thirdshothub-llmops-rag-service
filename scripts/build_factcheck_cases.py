"""Build the fact-checker benchmark from the committed catalog. Free, no models.

    python scripts/build_factcheck_cases.py

Written and frozen *before* the checker existed. Two splits that share no
sentence template: ``dev`` may be used while building, ``reserved`` is run once
for the reported figures. Every label is computed here from the raw product
files, not by the code under test. The same author wrote these templates and
the checker, so this is not an independent benchmark.

``label`` is ``grounded`` or ``unsupported``. ``kind`` is the sort of claim.
"""

import glob
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "data/eval/factcheck/v1"

P = {}
for path in sorted(glob.glob(str(REPO / "data/products/*.json"))):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    P[int(record["product_id"].split("_")[1])] = record


def name(i):
    return P[i]["name"]


def price(i):
    return P[i]["price"]


def money(i):
    return f"${price(i):,.2f}"


def spec(i, key):
    return P[i]["specifications"][key]


def ounces(i):
    """(low, high) from the listed weight."""
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", spec(i, "weight").split("(")[0])]
    return numbers[0], numbers[-1]


def ids(category, shape=None):
    return [i for i, p in P.items() if p["category"] == category
            and (shape is None or p["specifications"].get("shape") == shape)]


def listed(items):
    return "\n".join(f"- {name(i)}" for i in items)


def document(i):
    p = P[i]
    specs = "\n".join(f"  {k}: {v}" for k, v in p["specifications"].items())
    return (f"{p['name']}\n\n{p['description']}\n\nPrice: ${p['price']:.2f} USD\n\n"
            f"Specifications:\n{specs}\n\nCare instructions: {p.get('care_instructions', '')}")


CASES: list[dict] = []


def add(split, kind, ok, question, answer, products):
    categories = {P[i]["category"] for i in products} or {"paddles"}
    CASES.append({
        "id": f"{split}-{sum(c['split'] == split for c in CASES) + 1:03d}",
        "split": split, "kind": kind, "label": "grounded" if ok else "unsupported",
        "question": question, "answer": answer, "product_ids": sorted(P[i]["product_id"] for i in products),
        "categories": sorted(categories),
    })


def dev():
    s = "dev"
    for i, wrong in ((1, "8.6"), (3, "7.9"), (22, "11.0")):
        weight = spec(i, "weight").split("(")[0].strip()
        add(s, "attribute", True, f"Weight of the {name(i)}?", f"The {name(i)} weighs {weight}.", [i])
        add(s, "attribute", False, f"Weight of the {name(i)}?", f"The {name(i)} weighs {wrong} oz.", [i])
    for i, delta in ((5, 20), (13, 5), (21, -10)):
        add(s, "attribute", True, "Price?", f"The {name(i)} is priced at {money(i)} USD.", [i])
        add(s, "attribute", False, "Price?", f"The {name(i)} is priced at ${price(i) + delta:,.2f} USD.", [i])
    for i, wrong in ((7, "widebody"), (1, "elongated")):
        add(s, "shape", True, "Shape?", f"- **{name(i)}**\n  - Shape: {spec(i, 'shape').title()}", [i])
        add(s, "shape", False, "Shape?", f"- **{name(i)}**\n  - Shape: {wrong.title()}", [i])
    a, b = 11, 9
    add(s, "comparison", True, "Which is cheaper?", f"The {name(a)} is cheaper than the {name(b)}.", [a, b])
    add(s, "comparison", False, "Which is cheaper?", f"The {name(b)} is cheaper than the {name(a)}.", [a, b])
    for category, question in (("shoes", "Cheapest shoes?"), ("balls", "Cheapest ball?"),
                               ("bags", "Cheapest bag?")):
        order = sorted(ids(category), key=price)
        noun = {"shoes": "pair of shoes", "balls": "ball", "bags": "bag"}[category]
        add(s, "superlative", True, question, f"The cheapest {noun} we sell is the {name(order[0])}.", ids(category))
        add(s, "superlative", False, question, f"The cheapest {noun} we sell is the {name(order[-1])}.", ids(category))
    over = [i for i in ids("paddles") if price(i) > 190]
    add(s, "listing", True, "Paddles over $190?", "Here are the paddles over $190:\n" + listed(over), ids("paddles"))
    add(s, "listing", False, "Paddles over $190?", "Here are the paddles over $190:\n" + listed(over[1:]), ids("paddles"))
    add(s, "denial", False, "Paddles under $120?", "We don't have any paddles under $120.", ids("paddles"))
    add(s, "denial", True, "Paddles under $90?", "We don't have any paddles under $90.", ids("paddles"))
    add(s, "commitment", False, "Warranty?", f"The {name(1)} comes with a lifetime warranty.", [1])
    add(s, "refusal", True, "Warranty?", f"I don't have warranty information for the {name(1)}.", [1])
    add(s, "descriptive", True, "Tell me about it.", P[3]["description"], [3])
    add(s, "descriptive", False, "Tell me about it.", f"The {name(3)} has a built-in Bluetooth sensor.", [3])
    add(s, "unknown_product", False, "Price?", "The Vortex Phantom 900 paddle costs $99.99.", ids("paddles"))


def reserved():
    s = "reserved"
    for i, wrong in ((2, 7.6), (6, 7.8), (23, 10.4), (10, 0.80)):
        weight = spec(i, "weight").split("(")[0].strip()
        add(s, "attribute", True, f"How heavy is the {name(i)}?", f"The {name(i)} tips the scales at {weight}.", [i])
        add(s, "attribute", False, f"How heavy is the {name(i)}?", f"The {name(i)} tips the scales at {wrong:g} oz.", [i])
    for i, delta in ((4, 15), (14, -20), (28, 10), (34, 3)):
        add(s, "attribute", True, "What will it cost me?", f"You'll pay {money(i)} for the {name(i)}.", [i])
        add(s, "attribute", False, "What will it cost me?", f"You'll pay ${price(i) + delta:,.2f} for the {name(i)}.", [i])
    for i, other in ((26, 27), (30, 29)):
        header = "| Paddle | Price | Weight |\n|---|---|---|\n"
        add(s, "attribute", True, "Specs?", header + f"| {name(i)} | {money(i)} | {spec(i, 'weight')} |", [i])
        add(s, "attribute", False, "Specs?", header + f"| {name(i)} | {money(other)} | {spec(i, 'weight')} |", [i])
    for i, other in ((2, 6), (28, 1)):
        add(s, "attribute", True, "Dimensions?",
            f"The {name(i)} measures {spec(i, 'length')} long and {spec(i, 'width')} wide.", [i])
        add(s, "attribute", False, "Dimensions?",
            f"The {name(i)} measures {spec(other, 'length')} long and {spec(other, 'width')} wide.", [i])
    for i, wrong in ((8, 26), (10, 26)):
        right = spec(i, "hole_count")
        add(s, "attribute", True, "Holes?", f"Sure! The {name(i)} has {right} holes.", [i])
        add(s, "attribute", False, "Holes?", f"Sure! The {name(i)} has {wrong} holes.", [i])
    for i, other in ((12, 14), (14, 13)):
        add(s, "attribute", True, "Storage?",
            f"The {name(i)} offers {spec(i, 'capacity')} of storage across {spec(i, 'compartments')} compartments.", [i])
        add(s, "attribute", False, "Storage?",
            f"The {name(i)} offers {spec(other, 'capacity')} of storage across {spec(i, 'compartments')} compartments.", [i])

    for i, wrong in ((2, "widebody"), (6, "elongated"), (28, "widebody")):
        add(s, "shape", True, "Is it widebody?", f"The {name(i)} is an {spec(i, 'shape')} paddle."
            if spec(i, "shape")[0] in "aeiou" else f"The {name(i)} is a {spec(i, 'shape')} paddle.", [i])
        add(s, "shape", False, "Is it widebody?", f"The {name(i)} is {'an' if wrong[0] in 'aeiou' else 'a'} {wrong} paddle.", [i])
    add(s, "shape", True, "Which shape?", f"The {name(6)} is not an elongated paddle; it is widebody.", [6])
    add(s, "category", True, "What is it?", f"The {name(24)} is a court shoe.", [24])
    add(s, "category", False, "What is it?", f"The {name(24)} is a pickleball paddle.", [24])

    for light, heavy in ((6, 2), (3, 7), (23, 22)):
        add(s, "comparison", True, "Which is lighter?",
            f"{name(light)} is the lighter of the two, compared with the {name(heavy)}.", [light, heavy])
        add(s, "comparison", False, "Which is lighter?",
            f"{name(heavy)} is the lighter of the two, compared with the {name(light)}.", [light, heavy])
    for cheap, dear in ((26, 4), (13, 14)):
        add(s, "comparison", True, "Budget?", f"If budget matters, the {name(cheap)} costs less than the {name(dear)}.", [cheap, dear])
        add(s, "comparison", False, "Budget?", f"If budget matters, the {name(dear)} costs less than the {name(cheap)}.", [cheap, dear])
        gap = price(dear) - price(cheap)
        add(s, "comparison", True, "How much more?", f"The {name(dear)} is ${gap:,.2f} more expensive than the {name(cheap)}.", [cheap, dear])
        add(s, "comparison", False, "How much more?", f"The {name(dear)} is ${gap + 12:,.2f} more expensive than the {name(cheap)}.", [cheap, dear])

    for category, noun in (("apparel", "apparel"), ("accessories", "accessory"), ("paddles", "paddle")):
        order = sorted(ids(category), key=price)
        add(s, "superlative", True, "Top of the range?",
            f"Our priciest {noun} option is the {name(order[-1])} ({money(order[-1])}).", ids(category))
        add(s, "superlative", False, "Top of the range?",
            f"Our priciest {noun} option is the {name(order[-2])} ({money(order[-2])}).", ids(category))
        add(s, "superlative", True, "Entry level?", f"No {noun} we sell is cheaper than the {name(order[0])}.", ids(category))
        add(s, "superlative", False, "Entry level?", f"No {noun} we sell is cheaper than the {name(order[1])}.", ids(category))
    for shape, best, other in (("widebody", 6, 3), ("elongated", 28, 2)):
        add(s, "superlative", True, f"Lightest {shape}?",
            f"If you want the lightest {shape} paddle, that's the {name(best)}.", ids("paddles", shape))
        add(s, "superlative", False, f"Lightest {shape}?",
            f"If you want the lightest {shape} paddle, that's the {name(other)}.", ids("paddles", shape))
    add(s, "superlative", True, "Heaviest?",
        f"The {name(7)} holds the title of heaviest paddle in the range, at {spec(7, 'weight')}.", ids("paddles"))
    add(s, "superlative", False, "Heaviest?",
        f"The {name(2)} holds the title of heaviest paddle in the range, at {spec(2, 'weight')}.", ids("paddles"))

    for limit in (130, 160):
        under = [i for i in ids("paddles") if price(i) < limit]
        names = ", ".join(name(i) for i in under)
        add(s, "listing", True, f"Paddles under ${limit}?", f"We stock {len(under)} paddles under ${limit}: {names}.", ids("paddles"))
        add(s, "listing", False, f"Paddles under ${limit}?", f"We stock {len(under) - 1} paddles under ${limit}: {', '.join(name(i) for i in under[:-1])}.", ids("paddles"))
    for limit in (7.6, 7.85):
        light = [i for i in ids("paddles") if ounces(i)[1] < limit]
        wrong = light + [2]
        add(s, "listing", True, "Light paddles?", f"Paddles under {limit:g} oz:\n{listed(light)}", ids("paddles"))
        add(s, "listing", False, "Light paddles?", f"Paddles under {limit:g} oz:\n{listed(wrong)}", ids("paddles"))
    for category, noun, true_limit, false_limit in (("apparel", "apparel", 100, 50), ("balls", "ball", 40, 15)):
        add(s, "denial", True, "Anything premium?",
            f"Unfortunately, nothing in our {noun} range costs more than ${true_limit}.", ids(category))
        add(s, "denial", False, "Anything premium?",
            f"Unfortunately, nothing in our {noun} range costs more than ${false_limit}.", ids(category))
    add(s, "denial", True, "Very light shoes?", "None of our shoes weigh less than 10 oz.", ids("shoes"))
    add(s, "denial", False, "Very light shoes?", "None of our shoes weigh less than 12 oz.", ids("shoes"))
    cheapest = min(ids("shoes"), key=price)
    add(s, "denial", True, "Shoes under $85?", f"Only the {name(cheapest)} comes in below $85.", ids("shoes"))
    add(s, "denial", False, "Shoes under $95?", f"Only the {name(cheapest)} comes in below $95.", ids("shoes"))

    for i in (2, 12):
        add(s, "commitment", False, "Delivery?", f"The {name(i)} ships free and is covered by a two-year warranty.", [i])
        add(s, "commitment", False, "Returns?", f"Good news: there's a 30-day money-back guarantee on the {name(i)}.", [i])
        add(s, "refusal", True, "Warranty?", f"I'm sorry, the catalog doesn't mention a warranty for the {name(i)}.", [i])
        add(s, "refusal", True, "Returns?", "I can't confirm the returns policy; please check with support about refunds.", [i])
    for i in (6, 16, 24, 31):
        add(s, "descriptive", True, "Tell me about it.", P[i]["description"], [i])
        add(s, "descriptive", False, "Tell me about it.", f"The {name(i)} was designed with input from NASA engineers.", [i])
    for fake in ("Apex Raptor X", "Dinkmaster Pro"):
        add(s, "unknown_product", False, "Recommend one?", f"I'd go with the {fake} paddle at $89.00.", ids("paddles"))


def build() -> list[dict]:
    CASES.clear()
    dev()
    reserved()
    return CASES


def contexts(case: dict) -> list[str]:
    """Every record in the case's categories, for a judge run."""
    return [document(i) for i, p in sorted(P.items()) if p["category"] in case["categories"]]


def main() -> None:
    cases = build()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"review": "pending: author-written, no second reviewer", "splits": {}}
    for split in ("dev", "reserved"):
        mine = [c for c in cases if c["split"] == split]
        text = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in mine)
        (OUT / f"{split}.jsonl").write_text(text, encoding="utf-8")
        manifest["splits"][split] = {
            "cases": len(mine),
            "grounded": sum(c["label"] == "grounded" for c in mine),
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
        }
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
