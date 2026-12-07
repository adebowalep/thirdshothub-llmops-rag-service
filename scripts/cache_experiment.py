"""Semantic-cache experiment: paraphrases should hit, other products must not.

Run against a live server with an empty cache (stop server, `make
clear-cache`, restart). Similarity is recomputed here from the same
embedding model, relative to the first question.
"""

import argparse
import json
import math
import sys
import urllib.request
from pathlib import Path

from src.vectordb.embedder import embed

BASE = "How heavy is the Selkirk AMPED S2?"
PARAPHRASES = [
    "What is the weight of the Selkirk AMPED S2?",
    "What's the weight of the Selkirk AMPED S2 paddle?",
    "How much does the Selkirk AMPED S2 weigh?",
    "Selkirk AMPED S2 weight please?",
    "Can you tell me how heavy the Selkirk AMPED S2 is?",
    "Weight of the Selkirk AMPED S2?",
]
CONTROLS = [  # near-identical wording, different answer: a hit here is a bug
    "How heavy is the Selkirk Vanguard Power Air?",
    "How much does the Selkirk AMPED S2 cost?",
]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def ask(url: str, question: str) -> dict:
    request = urllib.request.Request(
        url + "/query",
        data=json.dumps({"question": question}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--output", type=Path, default=Path("evidence/cache_experiment.md"))
    args = parser.parse_args(argv)

    questions = [BASE, *PARAPHRASES, *CONTROLS]
    vectors = embed(questions)
    lines = [
        "Threshold: 0.85 (`src/cache/semantic.py`), plus the product/attribute guard.",
        "",
        "| role | question | similarity to first | cached | answer (start) |",
        "|---|---|---|---|---|",
    ]
    hits = false_hits = 0
    for index, (question, vector) in enumerate(zip(questions, vectors)):
        role = "seed" if index == 0 else "paraphrase" if question in PARAPHRASES else "control"
        body = ask(args.url, question)
        hit = bool(body.get("cached"))
        hits += hit and role == "paraphrase"
        false_hits += hit and role == "control"
        answer = body.get("answer", "")[:70].replace("\n", " ").replace("|", "/")
        lines.append(f"| {role} | {question} | {cosine(vectors[0], vector):.3f} | {hit} | {answer} |")
    lines += ["", f"Paraphrase hits: {hits}/{len(PARAPHRASES)}. False-positive control hits: {false_hits}/{len(CONTROLS)}."]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
