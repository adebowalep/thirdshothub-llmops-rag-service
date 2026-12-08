"""The integration scenarios through FastAPI, with the model provider faked.

Free, and run in CI. Routing, the catalog path, the cache (a real in-memory
Chroma collection), the fact-checker, redaction and both endpoints are the real
code. The model clients, retrieval and the guard models are stand-ins, so this
is **not** a live test: that is scripts/verify_fact_checker_live.py.
"""

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import chromadb
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import fact_checker_scenarios as suite  # noqa: E402

from src import metrics  # noqa: E402
from src.catalog.store import Catalog, read_directory  # noqa: E402
from src.config import settings  # noqa: E402
from src.gateway.app import create_app  # noqa: E402
from src.guardrails.wrapper import SAFE_FILTERED_MESSAGE  # noqa: E402
from src.models import QueryResponse, Source, TokenUsage  # noqa: E402

PRODUCTS = read_directory(Path(__file__).resolve().parents[2] / "data/products")


def _message(content: str):
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    choice = SimpleNamespace(message=SimpleNamespace(content=content))
    return SimpleNamespace(choices=[choice], usage=usage, model="fake")


def _embedding(text: str) -> list[float]:
    import fake_openai

    return fake_openai._vector(text)


class Engine:
    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch
        self.generated = self.judged = 0
        self.answer = ""
        self.products = copy.deepcopy(PRODUCTS)
        self.version = 1
        self._publish()

        store = chromadb.EphemeralClient()
        if any(c == "cache" or getattr(c, "name", "") == "cache" for c in store.list_collections()):
            store.delete_collection("cache")  # ephemeral clients share one in-process store
        patch = monkeypatch.setattr
        patch("src.cache.semantic._client", store)
        patch("src.cache.semantic.embed_query", _embedding)
        patch("src.gateway.router.classify", lambda question: "simple")
        patch("src.optimization.routes.classify", lambda question: "simple")
        sources = [Source(doc_id="prod_001", chunk_text="catalog text", similarity_score=0.9)]
        patch("src.optimization.routes.retrieve", lambda *a, **k: sources)
        patch("src.gateway.router.traced_pipeline", self._pipeline(sources))
        patch("src.optimization.routes.stream_completion", self._stream)
        patch("src.guardrails.llm_judge.output_guards._client", SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=self._judge))))
        patch("src.gateway.routes.is_off_topic", lambda answer: None)
        patch("src.optimization.routes.is_off_topic", lambda answer: None)
        patch("src.gateway.router.log_request", lambda *a: None)
        patch("src.optimization.routes.log_request", lambda *a: None)
        patch("src.gateway.routes.require_budget", lambda: None)
        self.client = TestClient(create_app())

    def _publish(self):
        catalog = Catalog(self.products, f"v{self.version}")
        self.catalog = catalog
        for target in ("src.verification.verifier.load_catalog", "src.verification.guard.load_catalog",
                       "src.gateway.router.load_catalog", "src.cache.semantic.load_catalog",
                       "src.rag.completeness.load_catalog", "src.cache.guard.load_catalog"):
            self.monkeypatch.setattr(target, lambda: catalog, raising=False)

    def change_price(self, product_id, price):
        self.products = copy.deepcopy(self.products)
        self.products[product_id]["price"] = price
        self.version += 1
        self._publish()

    def _pipeline(self, sources):
        def run(question, model, top_k):
            self.generated += 1
            return QueryResponse(answer=self.answer, sources=sources, confidence=0.9, model=model,
                                 tokens=TokenUsage(prompt_tokens=10, completion_tokens=5),
                                 cost_usd=0.0)

        return run

    def _stream(self, question, sources, model):
        self.generated += 1
        yield self.answer
        yield (self.answer, TokenUsage(prompt_tokens=10, completion_tokens=5), 0.0)

    def _judge(self, **_request):
        self.judged += 1
        return _message(json.dumps({"verdict": "SUPPORTED", "reason": "matches"}))

    def send(self, step, answer):
        self.answer = answer
        before = (self.generated, self.judged, metrics.snapshot())
        response = self.client.post(step.endpoint, json={"question": step.question})
        assert response.status_code == 200, response.text
        tokens = ""
        if step.endpoint == "/query/stream":
            events = [json.loads(line[6:]) for line in response.text.splitlines()
                      if line.startswith("data: ")]
            tokens = "".join(e["content"] for e in events if e["type"] == "token")
            body = events[-1]["response"]
        else:
            body = response.json()
        after = metrics.snapshot()
        decisions = [k.split(":", 1)[1] for k, v in after.items()
                     if k.startswith("fact_check:") and v > before[2].get(k, 0)]
        return {"answer": body["answer"], "blocked_by": body["blocked_by"], "cached": body["cached"],
                "model": body["model"], "tokens": tokens,
                "decision": decisions[0] if decisions else None,
                "generated": self.generated > before[0], "judged": self.judged > before[1]}


CATALOG = Catalog(PRODUCTS, "committed")


def test_scenarios_quote_the_service_message():
    assert suite.WITHHELD == SAFE_FILTERED_MESSAGE


def test_the_suite_covers_the_planned_groups():
    groups = [s.group for s in suite.build(CATALOG)]
    assert [groups.count(g) for g in ("correct", "incorrect", "descriptive", "exact", "cache")] == [3, 3, 3, 1, 1]
    assert groups.count("streaming") == 3 and groups.count("correction") == 1


@pytest.mark.parametrize("scenario", suite.build(CATALOG), ids=lambda s: s.id)
def test_scenario(scenario, monkeypatch):
    monkeypatch.setattr(settings, "stream_buffer_until_checked", scenario.strict_stream)
    engine = Engine(monkeypatch)
    records = suite.run_scenario(scenario, engine)
    assert not [(r["question"], r["problems"]) for r in records if r["problems"]]
