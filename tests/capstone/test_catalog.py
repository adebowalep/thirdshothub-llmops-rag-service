"""Schema, uniqueness and compatibility checks for the added products."""

import json

import pytest

from src.ingestion import validate_product
from src.models import Source
from src.vectordb.chunker import chunk_product

from tests.capstone._load import ROOT

ALL = sorted((ROOT / "data/products").glob("*.json"))
ADDED = [p for p in ALL if "tslabs" in p.name]
DEMO = sorted((ROOT / "data/inbox-demo").glob("*.json"))
VALID_DEMO = [p for p in DEMO if "missing_price" not in p.name]
CATEGORIES = {"paddles", "balls", "accessories", "apparel"}


def _read(path):
    return json.loads(path.read_text())


def test_at_least_five_new_products():
    assert len(ADDED) >= 5


@pytest.mark.parametrize("path", ADDED + VALID_DEMO, ids=lambda p: p.stem)
def test_new_product_matches_schema_and_is_labelled_fictional(path):
    product = _read(path)
    assert validate_product(product) is None
    assert product["category"] in CATEGORIES
    assert product["price"] > 0
    assert "Fictional" in product["description"]


def test_product_ids_are_unique_across_catalog_and_inbox_demo():
    ids = [_read(p)["product_id"] for p in ALL + DEMO]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("path", ADDED + VALID_DEMO, ids=lambda p: p.stem)
def test_chunk_carries_the_id_and_price_used_for_retrieval(path):
    product = _read(path)
    (chunk,) = chunk_product(product)
    assert chunk["metadata"]["product_id"] == product["product_id"]
    assert f"${product['price']:.2f}" in chunk["text"]
    assert Source(doc_id=product["product_id"], chunk_text=chunk["text"], similarity_score=0.5)


def test_additions_do_not_invalidate_golden_set_superlatives():
    """The golden answers name the extremes; new items must stay inside them."""
    added = [_read(p) for p in ADDED + VALID_DEMO]
    assert all(6.99 < p["price"] < 249.99 for p in added)
    assert not any("shoe" in p["name"].lower() for p in added)
    for product in added:
        specs = product["specifications"]
        assert specs.get("compartments", 0) < 8
        assert "fiberglass" not in str(specs.get("face_material", "")).lower()
        if product["category"] == "paddles":
            assert float(specs["width"].split()[0]) < 8.125


def test_inbox_demo_has_three_valid_and_one_invalid():
    assert len(VALID_DEMO) == 3
    (bad,) = [p for p in DEMO if p not in VALID_DEMO]
    assert "price" in validate_product(_read(bad))
