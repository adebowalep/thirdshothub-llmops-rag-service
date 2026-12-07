"""Quarantine gaps, cache invalidation and cache false-positive guard."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.cache.guard import conflicts
from src.cache.semantic import lookup
from src.ingestion import ingest_file, validate_product
from src.models import QueryResponse, TokenUsage

GOOD = {
    "product_id": "prod_900", "name": "N", "category": "paddles", "brand": "B",
    "price": 10.0, "description": "d", "specifications": {}, "care_instructions": "c",
}


def _ingest(path, failed):
    with patch("src.ingestion.watcher.embed", return_value=[[0.0]]), \
         patch("src.ingestion.watcher.add") as add, \
         patch("src.ingestion.watcher.clear_answer_cache") as clear:
        return ingest_file(path, failed_dir=failed, debounce_s=0.0), add, clear


@pytest.mark.parametrize("price", ["19.99", None, 0, -1, True, float("nan")])
def test_bad_price_is_rejected(price):
    assert "price" in validate_product(GOOD | {"price": price})


def test_string_price_is_quarantined_with_reason(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps(GOOD | {"price": "19.99"}))
    result, add, _ = _ingest(path, tmp_path / "failed")
    assert result is None and not add.called
    assert "price" in (tmp_path / "failed/p.json.error.txt").read_text()


def test_non_utf8_file_is_quarantined(tmp_path):
    path = tmp_path / "bin.json"
    path.write_bytes(b"\xff\xfe\x00garbage\x80")
    result, _, _ = _ingest(path, tmp_path / "failed")
    assert result is None
    assert (tmp_path / "failed/bin.json.error.txt").exists()


def test_reingestion_upserts_same_id_and_clears_cached_answers(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps(GOOD))
    first, add1, clear1 = _ingest(path, tmp_path / "failed")
    second, add2, _ = _ingest(path, tmp_path / "failed")
    assert first == second == "prod_900"
    assert add1.call_args.kwargs["ids"] == add2.call_args.kwargs["ids"] == ["prod_900"]
    clear1.assert_called_once()


def test_cache_clear_failure_does_not_fail_ingestion(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps(GOOD))
    with patch("src.ingestion.watcher.embed", return_value=[[0.0]]), \
         patch("src.ingestion.watcher.add"), \
         patch("src.ingestion.watcher.clear_answer_cache", side_effect=RuntimeError):
        assert ingest_file(path, failed_dir=tmp_path / "f", debounce_s=0.0) == "prod_900"


@pytest.mark.parametrize(
    "asked,cached",
    [
        ("How heavy is the Selkirk Vanguard Power Air?", "How heavy is the Selkirk AMPED S2?"),
        ("How much does the Selkirk AMPED S2 cost?", "How heavy is the Selkirk AMPED S2?"),
        ("Price of the JOOLA Hyperion CFS 14?", "Price of the JOOLA Hyperion CFS 16?"),
    ],
)
def test_guard_rejects_different_product_or_attribute(asked, cached):
    assert conflicts(asked, cached)


@pytest.mark.parametrize(
    "asked",
    [
        "What is the weight of the Selkirk AMPED S2?",
        "How much does the Selkirk AMPED S2 weigh?",
        "Selkirk AMPED S2 weight please?",
        "Can you tell me how heavy the Selkirk AMPED S2 is?",
        "What's the weight of the Selkirk AMPED?",
    ],
)
def test_guard_allows_paraphrases(asked):
    assert not conflicts(asked, "How heavy is the Selkirk AMPED S2?")


def test_lookup_misses_when_near_match_is_another_product():
    response = QueryResponse(
        answer="7.8 oz", sources=[], confidence=0.9, model="m",
        tokens=TokenUsage(prompt_tokens=1, completion_tokens=1), cost_usd=0.0,
    )
    collection = MagicMock()
    collection.count.return_value = 1
    collection.query.return_value = {
        "ids": [["cache:1"]], "distances": [[0.02]],
        "metadatas": [[{
            "question": "How heavy is the Selkirk AMPED S2?",
            "response": response.model_dump_json(),
            "created_at": datetime.now(timezone.utc).isoformat(), "ttl_s": 3600,
        }]],
    }
    with patch("src.cache.semantic._client") as client, \
         patch("src.cache.semantic.embed_query", return_value=[0.0]):
        client.get_or_create_collection.return_value = collection
        assert lookup("How heavy is the Selkirk Vanguard?") is None
        assert lookup("Selkirk AMPED S2 weight?").cached is True
