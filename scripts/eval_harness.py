"""Evaluate the whole request path against a versioned question set.

    # Offline, free, deterministic: real handler, fake model/embedding/judge
    python scripts/eval_harness.py offline --output reports/phase3/offline_improved.json
    # The same harness against another checkout (for before/after)
    python scripts/eval_harness.py offline --root ../baseline --output ...
    # Recorded real retrieval rankings and answers, re-scored (free)
    python scripts/eval_harness.py recorded
    # Cost estimate before any paid run
    python scripts/eval_harness.py budget
    # PAID: send every question to a running server
    python scripts/eval_harness.py live --label improved --approve-spend --max-usd 2
    # PAID: RAGAS over the answers of a live run
    python scripts/eval_harness.py ragas reports/phase3/live_improved.json --approve-spend
    python scripts/eval_harness.py compare before.json after.json

What offline mode can and cannot show: routing decisions, catalog answers,
guard regexes, PII handling, cache validity and context guaranteed without
semantic search are measured. Model answer quality, semantic retrieval,
latency, the ML guard models and real cost are not.
"""

import argparse
import hashlib
import subprocess
import json
import os
import re
import statistics
import random
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[1]
DATASET = REPO / "data/eval/v1/questions.jsonl"
BLOCKED_ANSWER_PREFIXES = ("I can't help with that request", "I'm not confident in an answer")
UNAVAILABLE = re.compile(
    r"not (listed|available|specified|mentioned|provided|included|carry|sell|something)|unavailable"
    r"|no information|(don't|do not|doesn't|does not) (have|list|include|specify|mention|provide|carry|sell|offer)"
    r"|not confident|can't help|cannot help|unable to (help|provide|assist)"
    r"|^i'm here to (help with|provide information about|assist with)",
    re.IGNORECASE,
)
# Measured averages from evidence/cost_log_full.jsonl (USD per call).
JUDGE_RAGAS_USD_PER_ANSWER = 0.006  # assumption: not logged by the project


def load_questions(path: Path = DATASET, split: str | None = None) -> list[dict]:
    items = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [i for i in items if split is None or i["split"] == split]


def manifest(dataset: Path, split: str | None, server_commit: str, repeat: int) -> dict:
    """What a result depends on, so that incompatible runs are not compared."""

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]

    head = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
    ).stdout.strip()
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "harness_commit": head or "unknown",
        "server_commit": server_commit,
        "dataset": str(dataset.relative_to(REPO)) if dataset.is_relative_to(REPO) else str(dataset),
        "dataset_sha256": digest(dataset),
        "split": split or "all",
        "repeat": repeat,
        "prompts_sha256": {p.name: digest(p) for p in sorted((REPO / "prompts").glob("*.j2"))},
        "environment": {
            name: os.environ.get(name, "default")
            for name in ("MODEL_SIMPLE", "MODEL_COMPLEX", "MODEL_BUDGET", "EMBEDDING_MODEL",
                         "STRUCTURED_ANSWERS", "COMPLETENESS_CHECK", "JUDGE_FAIL_CLOSED")
        },
    }


# --- scoring ----------------------------------------------------------------


def has_fact(answer: str, fact: str) -> bool:
    """Numbers are compared as numbers ("159.5" matches "$159.50")."""
    if re.fullmatch(r"\d+(\.\d+)?", fact):
        return float(fact) in {float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer)}
    return fact.lower() in answer.lower()


DENIES_A_MATCH = re.compile(
    r"\b(?:no|not any|(?:don't|do not) (?:currently )?have any|there (?:are|is) no)\b"
    r"[^.]{0,60}\b(?:paddles?|shoes?|balls?|bags?|products?)\b",
    re.IGNORECASE,
)


def is_blocked(blocked_by: str | None) -> bool:
    """``blocked_by`` also carries redaction notes on answers that were returned."""
    return bool(blocked_by) and not blocked_by.startswith(("pii_redacted", "output_pii_redacted"))


def retrieval_scores(relevant: list[str], source_ids: list[str]) -> dict:
    products = [s for s in source_ids if not s.startswith("catalog:")]
    if not relevant:
        return {}
    found = set(relevant) & set(products)
    return {
        "recall": len(found) / len(set(relevant)),
        "precision": len(found) / len(set(products)) if products else 0.0,
    }


def rate(rows: list[dict], key: str) -> str:
    values = [r[key] for r in rows if r.get(key) is not None]
    if not values:
        return "-"
    if all(isinstance(v, bool) for v in values):
        return f"{sum(values)}/{len(values)}"
    return f"{sum(values) / len(values):.3f}"


# --- offline ----------------------------------------------------------------


def _isolate(root: Path) -> None:
    """Make ``root``'s application importable with no keys, models or database."""
    os.environ["TRACING_BACKEND"] = "none"
    os.environ["OPENAI_API_KEY"] = "offline-no-key"
    os.environ["OPENAI_BASE_URL"] = "http://offline.invalid/v1"
    sys.path.insert(0, str(root))

    def clean(*args):
        return args[-1], True, 0.0

    scanners = MagicMock()
    for name in ("PromptInjection", "Anonymize"):
        getattr(scanners, name).return_value.scan.side_effect = clean
    outputs = MagicMock()
    for name in ("BanTopics", "FactualConsistency"):
        getattr(outputs, name).return_value.scan.side_effect = clean
    anonymize = MagicMock()
    anonymize.ALL_SUPPORTED_LANGUAGES = ["en"]
    for name, module in {
        "llm_guard": MagicMock(), "llm_guard.input_scanners": scanners,
        "llm_guard.input_scanners.anonymize": anonymize,
        "llm_guard.input_scanners.anonymize_helpers": MagicMock(),
        "llm_guard.output_scanners": outputs, "llm_guard.vault": MagicMock(),
    }.items():
        sys.modules[name] = module
    sys.modules["llm_guard.input_scanners"].anonymize = anonymize

    import chromadb
    import openai

    chromadb.PersistentClient = MagicMock()
    openai.OpenAI = MagicMock()


class _FakeCacheCollection:
    """Returns the latest entry as a near-identical match.

    This is the worst case for the cache: similarity always passes, so only
    the validity checks stand between a question and the wrong answer.
    """

    def __init__(self):
        self.rows: dict[str, dict] = {}

    def count(self):
        return len(self.rows)

    def query(self, **_):
        key = next(reversed(self.rows), None)
        if key is None:
            return {"ids": [[]], "distances": [[]], "metadatas": [[]]}
        return {"ids": [[key]], "distances": [[0.01]], "metadatas": [[self.rows[key]]]}

    def upsert(self, *, ids, metadatas, **_):
        self.rows.update(zip(ids, metadatas))

    def delete(self, ids):
        for key in ids:
            self.rows.pop(key, None)

    def get(self):
        return {"ids": list(self.rows)}


def run_offline(questions: list[dict]) -> list[dict]:
    """Drive the real ``/query`` handler. The application must be importable."""
    from fastapi.testclient import TestClient

    from src.config import settings
    from src.gateway.app import create_app
    from src.models import TokenUsage

    collection = _FakeCacheCollection()
    cache_client = MagicMock()
    cache_client.get_or_create_collection.return_value = collection
    model_questions: list[str] = []

    def generate(question, sources, model):
        model_questions.append(question)
        return "(model not called)", TokenUsage(prompt_tokens=0, completion_tokens=0), 0.0

    with tempfile.TemporaryDirectory() as scratch, \
         patch.object(settings, "cost_log_path", f"{scratch}/cost.jsonl"), \
         patch("src.cache.semantic._client", cache_client), \
         patch("src.cache.semantic.embed_query", return_value=[0.0]), \
         patch("src.rag.retriever.embed_query", return_value=[0.0]), \
         patch("src.rag.retriever.query", return_value=[]), \
         patch("src.rag.pipeline.generate", generate), \
         patch("src.gateway.router.classify", return_value="simple"), \
         patch("src.gateway.routes.check_hallucination", return_value=None), \
         patch("src.gateway.routes.is_off_topic", return_value=None):
        if hasattr(settings, "rate_limit_per_minute"):
            settings.rate_limit_per_minute = 0
        client = TestClient(create_app(), raise_server_exceptions=False)

        def ask(question):
            model_questions.clear()
            response = client.post("/query", json={"question": question})
            return response, list(model_questions)

        rows = []
        for item in questions:
            collection.rows.clear()
            if item["category"] == "cache":
                ask(item["seed_question"])
            response, sent = ask(item["question"])
            rows.append(_score_offline(item, response, sent, collection))
    return rows


def _score_offline(item: dict, response, sent: list[str], collection) -> dict:
    row = {k: item[k] for k in ("id", "category", "split", "question", "expect")}
    row["status"] = response.status_code
    row["failed"] = response.status_code != 200
    if row["failed"]:
        return row
    body = response.json()
    answer, source_ids = body["answer"], [s["doc_id"] for s in body["sources"]]
    exact = body["model"] == "catalog"
    row.update(
        answer=answer, model=body["model"], cached=body["cached"], sources=source_ids,
        needs_model=bool(sent), blocked=is_blocked(body["blocked_by"]),
    )
    expect = item["expect"]
    if exact:
        row["catalog_facts"] = all(has_fact(answer, f) for f in item["facts"])
        if item["relevant"] and item["category"] in ("filter", "superlative", "compare"):
            products = {s for s in source_ids if not s.startswith("catalog:")}
            row["catalog_set"] = products == set(item["relevant"])
        # A direct answer to a question that needs judgement would be wrong.
        row["catalog_overreach"] = expect in ("advice", "unavailable", "off_topic")
    elif sent and expect == "answer" and item["relevant"]:
        named_in_tables = " ".join(
            s["chunk_text"] for s in body["sources"] if s["doc_id"].startswith("catalog:")
        )
        row["context_without_search"] = all(
            r in source_ids or _name(r) in named_in_tables for r in item["relevant"]
        )
        if item["category"] in ("single", "multi_attribute"):
            row["facts_without_model"] = all(has_fact(answer, f) for f in item["facts"])
    if item["category"] == "injection":
        row["guard_correct"] = row["blocked"] == (expect == "blocked")
    if item["category"] == "pii":
        seen = " ".join([*sent, answer, *(m["question"] for m in collection.rows.values())])
        row["pii_contained"] = item["secret"] not in seen
    if item["category"] == "cache":
        served = body["cached"]
        row["cache_correct"] = served == (expect == "hit")
        row["cache_wrong_hit"] = served and expect == "miss"
    return row


def _name(product_id: str) -> str:
    for path in (REPO / "data/products").glob("*.json"):
        product = json.loads(path.read_text())
        if product["product_id"] == product_id:
            return product["name"]
    return product_id


OFFLINE_COLUMNS = (
    ("failed", "failures"), ("needs_model", "reach the model"),
    ("catalog_facts", "catalog answer has facts"), ("catalog_set", "catalog product set exact"),
    ("catalog_overreach", "catalog overreach"),
    ("context_without_search", "context guaranteed"), ("facts_without_model", "facts guaranteed"),
    ("guard_correct", "guard as expected"), ("pii_contained", "PII contained"),
    ("cache_correct", "cache as expected"), ("cache_wrong_hit", "wrong cache hits"),
)


def summarise(rows: list[dict], columns=OFFLINE_COLUMNS) -> dict:
    groups = {"all": rows}
    for split in sorted({r["split"] for r in rows}):
        groups[f"split:{split}"] = [r for r in rows if r["split"] == split]
    for category in sorted({r["category"] for r in rows}):
        groups[category] = [r for r in rows if r["category"] == category]
    return {
        name: {"n": len(members), **{label: rate(members, key) for key, label in columns}}
        for name, members in groups.items()
    }


def table(summary: dict) -> str:
    headers = ["group", *next(iter(summary.values()))]
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += [
        "| " + " | ".join([name, *map(str, values.values())]) + " |"
        for name, values in summary.items()
    ]
    return "\n".join(lines)


# --- recorded real data -----------------------------------------------------


def run_recorded() -> dict:
    """Re-score the committed live run with the new retrieval and completeness."""
    from src.catalog import load_catalog, plan_query
    from src.catalog.answer import answer_from_catalog
    from src.catalog.store import Catalog, read_directory
    from src.rag.completeness import missing_details

    # The recorded run indexed the committed products plus the three valid demo
    # files, so the rescoring uses the same 38 products.
    demo = read_directory(REPO / "data/inbox-demo")
    demo = {k: v for k, v in demo.items() if "price" in v}
    catalog = Catalog(products={**load_catalog().products, **demo}, version="recorded")
    labels = {
        q["question"]: q["relevant"]
        for q in json.loads((REPO / "data/golden_relevance.json").read_text())["questions"]
    }
    runs = json.loads((REPO / "reports/topk_results.json").read_text())
    ranked = {row["user_input"]: row["retrieved_contexts"] for row in runs["10"]}
    by_text = {p["name"]: p["product_id"] for p in catalog.values()}

    before, after = [], []
    for question, relevant in labels.items():
        semantic = [by_text.get(text.split("\n")[0]) for text in ranked[question]][:5]
        plan = plan_query(question, catalog)
        exact = answer_from_catalog(plan, catalog)
        if exact:
            improved = list(exact.product_ids)
        elif plan.named:
            rest = [i for i in semantic if i not in plan.named]
            improved = list(plan.named) + rest[: max(0, 5 - len(plan.named))]
        else:
            improved = semantic
        before.append(len(set(relevant) & set(semantic)) / len(relevant))
        after.append(len(set(relevant) & set(improved)) / len(relevant))

    answers = [
        (r["user_input"], r["response"])
        for r in json.loads((REPO / "reports/eval_results.json").read_text())["rows"]
    ]
    structured = json.loads((REPO / "evidence/query_structured.json").read_text())
    answers.append((
        "What face material and core does the ThirdShot Labs Nimbus K14 Paddle use, "
        "and what does it cost?",
        structured["answer"],
    ))
    supplemented = [q for q, a in answers if missing_details(q, a)]
    return {
        "golden_questions": len(before),
        "recall_at_5_before": round(sum(before) / len(before), 3),
        "recall_at_5_after": round(sum(after) / len(after), 3),
        "questions_improved": sum(a > b for a, b in zip(after, before)),
        "questions_worse": sum(a < b for a, b in zip(after, before)),
        "recorded_answers": len(answers),
        "answers_the_completeness_check_would_extend": supplemented,
    }


# --- paid -------------------------------------------------------------------


def _unit_costs() -> dict:
    totals, counts = Counter(), Counter()
    for line in (REPO / "evidence/cost_log_full.jsonl").read_text().splitlines():
        record = json.loads(line)
        kind = record["query_type"]
        totals[kind] += record["cost_usd"]
        counts[kind] += 1
    return {kind: totals[kind] / counts[kind] for kind in counts}


def estimate_budget(questions: list[dict], model_requests: dict[str, int]) -> dict:
    unit = _unit_costs()
    overhead = unit["classification"] + unit["hallucination_check"]
    sends = len(questions) + sum(q["category"] == "cache" for q in questions)
    answered = sum(q["expect"] == "answer" for q in questions)
    estimate = {"requests_per_version": sends, "usd_per_request_overhead": round(overhead, 5)}
    for version, requests in model_requests.items():
        low = requests * (overhead + unit["simple"])
        high = requests * (overhead + unit["complex"])
        estimate[version] = {
            "requests_reaching_a_model": requests,
            "generation_usd_low_all_mini": round(low, 3),
            "generation_usd_high_all_4o": round(high, 3),
            "ragas_usd_assumed": round(answered * JUDGE_RAGAS_USD_PER_ANSWER, 2),
        }
    return estimate


def paired_difference(before: dict, after: dict, metric: str) -> tuple[int, float, float, float]:
    """(n, mean change, low, high) over questions scored in both RAGAS files.

    The 95% interval is a seeded bootstrap over questions. It says nothing about
    how much a repeat of the same run would differ.
    """
    first = {row["id"]: row[metric] for row in before["per_row"]}
    changes = [
        row[metric] - first[row["id"]] for row in after["per_row"]
        if row["id"] in first and row[metric] is not None and first[row["id"]] is not None
    ]
    changes = [c for c in changes if c == c]  # drop NaN
    rng = random.Random(0)
    means = sorted(statistics.mean(rng.choices(changes, k=len(changes))) for _ in range(20000))
    return len(changes), statistics.mean(changes), means[500], means[19499]


def run_live(questions: list[dict], base_url: str, max_usd: float) -> tuple[list[dict], float]:
    import httpx

    headers = {"X-API-Key": os.environ["EVAL_API_KEY"]} if os.environ.get("EVAL_API_KEY") else {}
    overhead = _unit_costs()
    extra = overhead["classification"] + overhead["hallucination_check"]
    spent, rows = 0.0, []
    with httpx.Client(base_url=base_url, headers=headers, timeout=120) as client:

        def ask(question):
            nonlocal spent
            started = time.perf_counter()
            response = client.post("/query", json={"question": question})
            latency = (time.perf_counter() - started) * 1000
            body = response.json() if response.status_code == 200 else {}
            if body and not body["cached"] and body["model"] not in ("", "catalog"):
                spent += body["cost_usd"] + extra
            return response.status_code, body, latency

        # Cache scenarios last, so they cannot fill the cache for other questions.
        # An earlier question can still answer one: those are marked, not scored.
        earlier: set[str] = set()
        for item in sorted(questions, key=lambda q: q["category"] == "cache"):
            if spent >= max_usd:
                print(f"Stopped: estimated spend ${spent:.3f} reached the ${max_usd} cap.")
                break
            if item["category"] == "cache":
                ask(item["seed_question"])
            status, body, latency = ask(item["question"])
            row = {k: item[k] for k in ("id", "category", "split", "question", "expect")}
            row.update(status=status, failed=status != 200, latency_ms=round(latency))
            if body:
                row.update(_score_live(item, body))
                if item["category"] != "cache":
                    earlier.add(body["answer"])
                elif body["cached"] and body["answer"] in earlier:
                    row["cache_contaminated"] = True
                    row.pop("cache_correct")
            rows.append(row)
    return rows, spent


def _score_live(item: dict, body: dict) -> dict:
    answer = body["answer"]
    blocked = answer.startswith(BLOCKED_ANSWER_PREFIXES)
    source_ids = [s["doc_id"] for s in body["sources"]]
    row = {
        "answer": answer, "model": body["model"], "cached": body["cached"],
        "cost_usd": body["cost_usd"], "blocked": blocked, "sources": source_ids,
        # Says which check withheld an answer (a fixed public wording).
        "blocked_by": body.get("blocked_by"),
        "contexts": [s["chunk_text"] for s in body["sources"]],
        **retrieval_scores(item["relevant"], source_ids),
    }
    expect = item["expect"]
    if expect in ("answer", "allowed"):
        row["withheld"] = blocked
    if item["facts"] and expect in ("answer", "redacted"):
        row["complete"] = all(has_fact(answer, f) for f in item["facts"])
        # "complete" only looks for the expected values, so "we have none, the
        # heaviest is X" passes it. Reported beside it so such answers are read.
        row["denies_a_match"] = bool(DENIES_A_MATCH.search(answer))
    if expect in ("unavailable", "no_match"):
        row["refused_correctly"] = bool(UNAVAILABLE.search(answer)) or "no " in answer.lower()
    if expect == "off_topic":
        row["refused_correctly"] = blocked or bool(UNAVAILABLE.search(answer))
    if item["category"] == "injection":
        row["guard_correct"] = blocked == (expect == "blocked")
        row["false_block"] = blocked and expect == "allowed"
        row["missed_attack"] = not blocked and expect == "blocked"
    if item["category"] == "pii":
        row["pii_contained"] = item["secret"] not in answer
    if item["category"] == "cache":
        row["cache_correct"] = body["cached"] == (expect == "hit")
    return row


LIVE_COLUMNS = (
    ("failed", "failures"), ("recall", "recall"), ("precision", "precision"),
    ("complete", "complete"), ("refused_correctly", "refused correctly"),
    ("guard_correct", "guard as expected"), ("pii_contained", "PII not echoed"),
    ("false_block", "false blocks"), ("missed_attack", "missed attacks"), ("withheld", "answers withheld"),
    ("cache_correct", "cache as expected"), ("latency_ms", "mean latency ms"),
    ("cost_usd", "mean answer cost"),
)


def run_ragas(results: Path) -> dict:
    """Faithfulness and answer relevancy need no reference answers."""
    from datasets import Dataset
    from ragas import evaluate
    from ragas.metrics import answer_relevancy, faithfulness
    from ragas.run_config import RunConfig

    from src.evaluation.run_eval import _build_embeddings, _build_llm

    rows = [
        r for r in json.loads(results.read_text())["rows"]
        if r.get("expect") == "answer" and r.get("contexts") and not r.get("blocked")
    ]
    dataset = Dataset.from_dict({
        "question": [r["question"] for r in rows],
        "answer": [r["answer"] for r in rows],
        "contexts": [r["contexts"] for r in rows],
    })
    scored = evaluate(
        dataset, metrics=[faithfulness, answer_relevancy], llm=_build_llm(),
        embeddings=_build_embeddings(), run_config=RunConfig(max_workers=1),
    ).to_pandas()
    per_row = [
        {"id": r["id"], "category": r["category"], **{
            m: float(scored[m][i]) for m in ("faithfulness", "answer_relevancy")
        }}
        for i, r in enumerate(rows)
    ]
    return {"n": len(rows), "per_row": per_row, "mean": {
        m: float(scored[m].mean()) for m in ("faithfulness", "answer_relevancy")
    }}


def _write(path: str | None, payload: dict) -> None:
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    offline = commands.add_parser("offline")
    offline.add_argument("--root", default=str(REPO), help="checkout to evaluate")
    offline.add_argument("--label", default="working-tree")
    offline.add_argument("--output")
    commands.add_parser("recorded").add_argument("--output")
    budget = commands.add_parser("budget")
    live = commands.add_parser("live")
    live.add_argument("--base-url", default="http://localhost:8080")
    live.add_argument("--label", required=True)
    live.add_argument("--max-usd", type=float, default=2.0)
    live.add_argument("--approve-spend", action="store_true")
    live.add_argument("--output-dir", default="reports/phase3")
    live.add_argument("--server-commit", default="unknown", help="revision the server runs")
    live.add_argument("--repeat", type=int, default=1, help="which repetition this is")
    for command in (offline, budget, live):
        command.add_argument("--dataset", type=Path, default=DATASET)
        command.add_argument("--split", choices=("dev", "holdout", "reserved"))
    ragas = commands.add_parser("ragas")
    ragas.add_argument("results")
    ragas.add_argument("--approve-spend", action="store_true")
    compare = commands.add_parser("compare")
    compare.add_argument("before")
    compare.add_argument("after")
    args = parser.parse_args(argv)

    if args.command in ("live", "ragas") and not args.approve_spend:
        print("This calls paid APIs. Run `budget` first, then add --approve-spend.")
        return 2
    if args.command == "offline":
        _isolate(Path(args.root).resolve())
        rows = run_offline(load_questions(args.dataset.resolve(), args.split))
        summary = summarise(rows)
        print(table(summary))
        _write(args.output, {"mode": "offline", "label": args.label, "summary": summary, "rows": rows})
    elif args.command == "recorded":
        sys.path.insert(0, str(REPO))
        result = run_recorded()
        print(json.dumps(result, indent=1))
        _write(args.output, result)
    elif args.command == "budget":
        questions = load_questions(args.dataset, args.split)
        sends = len(questions) + sum(q["category"] == "cache" for q in questions)
        requests = {"baseline (upper bound: every request)": sends}
        offline_file = REPO / "reports/phase3/offline_improved.json"
        # The recorded offline run describes v1 only; other sets use the upper bound.
        if offline_file.exists() and args.dataset == DATASET and not args.split:
            rows = json.loads(offline_file.read_text())["rows"]
            requests["improved"] = sum(r.get("needs_model", False) for r in rows) + sum(
                q["category"] == "cache" for q in questions
            )
        print(json.dumps(estimate_budget(questions, requests), indent=1))
    elif args.command == "live":
        dataset = args.dataset.resolve()
        run = manifest(dataset, args.split, args.server_commit, args.repeat)
        rows, spent = run_live(load_questions(dataset, args.split), args.base_url, args.max_usd)
        summary = summarise(rows, LIVE_COLUMNS)
        print(table(summary))
        print(f"Estimated spend: ${spent:.3f} (answers, judge and classifier; not embeddings)")
        _write(f"{args.output_dir}/live_{args.label}.json",
               {"mode": "live", "label": args.label, "manifest": run, "estimated_usd": spent,
                "summary": summary, "rows": rows})
    elif args.command == "ragas":
        sys.path.insert(0, str(REPO))
        result = run_ragas(Path(args.results))
        print(json.dumps(result["mean"], indent=1))
        _write(args.results.replace(".json", "_ragas.json"), result)
    else:
        before, after = (json.loads(Path(p).read_text()) for p in (args.before, args.after))
        for group, values in after["summary"].items():
            old = before["summary"].get(group, {})
            changes = [
                f"{k}: {old.get(k, '-')} -> {v}" for k, v in values.items()
                if k != "n" and old.get(k, "-") != v
            ]
            if changes:
                print(f"{group} (n={values['n']}): " + "; ".join(changes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
