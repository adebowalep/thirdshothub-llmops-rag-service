"""Catalog synchronisation: duplicates, updates, deletions and interruptions."""

import json
import os
import time
from unittest.mock import patch

import pytest

from src.catalog import load_catalog
from src.config import settings
from src.ingestion.watcher import ingest_file, sweep_inbox
from tests.capstone._load import load

sync_cli = load("scripts/sync_catalog.py")

PRODUCT = {
    "product_id": "prod_900", "name": "Test Paddle Zephyr", "category": "paddles",
    "brand": "TestCo", "price": 50.0, "description": "d",
    "specifications": {"weight": "8 oz"}, "care_instructions": "wipe",
}


class FakeIndex:
    def __init__(self):
        self.rows: dict[str, str] = {}
        self.embeds = 0

    def embed(self, texts):
        self.embeds += 1
        return [[0.0]] * len(texts)

    def add(self, *, documents, embeddings, metadatas, ids):
        self.rows.update(zip(ids, documents))

    def delete(self, ids):
        for key in ids:
            self.rows.pop(key, None)


@pytest.fixture
def index(tmp_path, monkeypatch):
    fake = FakeIndex()
    empty = tmp_path / "products"
    empty.mkdir()
    monkeypatch.setattr(settings, "catalog_dir", str(empty))
    with patch("src.ingestion.watcher.embed", fake.embed), \
         patch("src.ingestion.watcher.add", fake.add), \
         patch("src.ingestion.watcher.delete", fake.delete), \
         patch("src.ingestion.watcher.is_indexed", lambda key: key in fake.rows), \
         patch("src.ingestion.watcher.clear_answer_cache"):
        yield fake


def _drop(tmp_path, payload, name="p.json"):
    path = tmp_path / name
    path.write_text(json.dumps(payload))
    return ingest_file(path, failed_dir=tmp_path / "failed", debounce_s=0)


def test_new_then_duplicate_is_embedded_once(index, tmp_path):
    assert _drop(tmp_path, PRODUCT) == _drop(tmp_path, PRODUCT) == "prod_900"
    assert index.embeds == 1 and "prod_900" in load_catalog().products


def test_update_replaces_the_product_and_changes_the_catalog_version(index, tmp_path):
    _drop(tmp_path, PRODUCT)
    before = load_catalog().version
    _drop(tmp_path, PRODUCT | {"price": 40.0})
    assert load_catalog().products["prod_900"]["price"] == 40.0
    assert "$40.00" in index.rows["prod_900"] and load_catalog().version != before


def test_invalid_update_keeps_the_previous_version(index, tmp_path):
    _drop(tmp_path, PRODUCT)
    assert _drop(tmp_path, PRODUCT | {"price": -1}) is None
    assert load_catalog().products["prod_900"]["price"] == 50.0 and "$50.00" in index.rows["prod_900"]


def test_interrupted_update_changes_nothing_and_can_be_retried(index, tmp_path):
    _drop(tmp_path, PRODUCT)
    with patch("src.ingestion.watcher.embed", side_effect=TimeoutError):
        with pytest.raises(TimeoutError):
            _drop(tmp_path, PRODUCT | {"price": 40.0})
    assert load_catalog().products["prod_900"]["price"] == 50.0
    _drop(tmp_path, PRODUCT | {"price": 40.0})
    assert load_catalog().products["prod_900"]["price"] == 40.0


def test_delete_event_removes_product_and_repeats_safely(index, tmp_path):
    _drop(tmp_path, PRODUCT)
    event = {"action": "delete", "product_id": "prod_900"}
    assert _drop(tmp_path, event, "d.json") == "prod_900"
    assert _drop(tmp_path, event, "d.json") == "prod_900"
    assert "prod_900" not in index.rows and "prod_900" not in load_catalog().products


def test_failed_vector_removal_still_hides_the_product(index, tmp_path):
    _drop(tmp_path, PRODUCT)
    with patch("src.ingestion.watcher.delete", side_effect=RuntimeError):
        _drop(tmp_path, {"action": "delete", "product_id": "prod_900"}, "d.json")
    assert "prod_900" not in load_catalog().products

    from src.models import Source
    from src.rag.retriever import retrieve

    stale = [Source(doc_id="prod_900", chunk_text="old", similarity_score=0.9)]
    with patch("src.rag.retriever.embed_query", return_value=[0.0]), \
         patch("src.rag.retriever.query", return_value=stale):
        assert retrieve("anything at all") == []


@pytest.mark.parametrize("event", [
    {"action": "delete"},
    {"action": "delete", "product_id": "prod_404"},
    {"action": "purge", "product_id": "prod_900"},
    {**PRODUCT, "action": "delete"},
])
def test_suspicious_delete_events_are_quarantined(index, tmp_path, event):
    _drop(tmp_path, PRODUCT)
    assert _drop(tmp_path, event, "bad.json") is None
    assert "prod_900" in index.rows
    assert (tmp_path / "failed/bad.json.error.txt").exists()


def test_sweep_applies_missed_files_without_resurrecting_deletions(index, tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "p.json").write_text(json.dumps(PRODUCT))
    old = time.time() - 60
    os.utime(inbox / "p.json", (old, old))
    assert sweep_inbox(inbox, inbox / "failed") == 1
    assert sweep_inbox(inbox, inbox / "failed") == 0
    _drop(tmp_path, {"action": "delete", "product_id": "prod_900"}, "d.json")
    assert sweep_inbox(inbox, inbox / "failed") == 0
    assert "prod_900" not in index.rows


def _plan(desired, current, errors=(), force=False):
    return sync_cli.make_plan(desired, list(errors), set(current), {"products": {}}, force=force)


def test_reconcile_plans_removal_of_stale_products():
    desired = {f"p{i}": PRODUCT for i in range(9)}
    plan = _plan(desired, [*desired, "stale"])
    assert plan["delete"] == ["stale"] and plan["refusal"] is None


@pytest.mark.parametrize("desired, current, errors, words", [
    ({"p1": PRODUCT}, ["p1", "p2"], ["x.json: bad"], "unreadable"),
    ({}, ["p1"], [], "no products"),
    ({"p1": PRODUCT}, ["p1", "p2", "p3"], [], "--force"),
])
def test_reconcile_refuses_risky_deletions(desired, current, errors, words):
    assert words in _plan(desired, current, errors)["refusal"]


def test_reconcile_never_removes_inbox_products():
    state = {"products": {"p9": {"hash": "h", "source": "inbox"}, "old": {"hash": "h", "source": "catalog"}}}
    desired = {f"p{i}": PRODUCT for i in range(8)}
    plan = sync_cli.make_plan(desired, [], {*desired, "p9", "old"}, state, force=False)
    assert plan["delete"] == ["old"]


def test_reconcile_does_not_resurrect_a_deleted_product(tmp_path):
    (tmp_path / "p.json").write_text(json.dumps(PRODUCT))
    later = time.time() + 60
    desired, errors = sync_cli.desired_products([tmp_path], {"prod_900": later})
    assert desired == {} and errors == []
