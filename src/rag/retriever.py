"""Hybrid retrieval: semantic search, plus exact catalog records when named.

- Descriptive questions: vector search, as before.
- Questions naming products: those products' records come first, so a named
  product is never missed because another ranked higher.
- Questions scoped to a category or brand: a compact table of every product in
  scope is added, so the model can see all candidates, not just ``top_k``.
"""

import logging

from src import metrics
from src.catalog import load_catalog, plan_query
from src.catalog.answer import scope
from src.catalog.attributes import LABELS, value_of
from src.catalog.store import Catalog, read_manifest
from src.models import Source
from src.vectordb import chunk_product, embed_query, query
from src.safe_log import log_failure

LOGGER = logging.getLogger(__name__)

FACTS_PREFIX = "catalog:"
_MAX_PINNED = 8
_MAX_FACT_ROWS = 40
_TABLE_ATTRIBUTES = (
    "price", "weight", "face_material", "core", "shape", "hole_count", "indoor_outdoor",
    "capacity", "compartments", "material",
)


def product_source(product: dict, score: float = 1.0) -> Source:
    """A source built from the catalog record, identical to the indexed chunk."""
    return Source(
        doc_id=product["product_id"],
        chunk_text=chunk_product(product)[0]["text"],
        similarity_score=score,
    )


def _facts_table(products: list[dict], title: str) -> Source:
    lines = [f"Complete list of {title} in the catalog ({len(products)}):"]
    for product in products[:_MAX_FACT_ROWS]:
        values = [
            f"{LABELS[a].lower()}: {value}"
            for a in _TABLE_ATTRIBUTES
            if (value := value_of(product, a)) is not None
            and not (a == "material" and product.get("specifications", {}).get("face_material"))
        ]
        lines.append(f"- {product['name']}; " + "; ".join(values))
    return Source(doc_id=f"{FACTS_PREFIX}{title}", chunk_text="\n".join(lines), similarity_score=0.0)


def confidence_of(sources: list[Source]) -> float:
    """Mean similarity of the product sources (facts tables are not scored)."""
    scores = [s.similarity_score for s in sources if not s.doc_id.startswith(FACTS_PREFIX)]
    return sum(scores) / len(scores) if scores else 0.0


def _augment(question: str, semantic: list[Source], catalog: Catalog, top_k: int) -> list[Source]:
    plan = plan_query(question, catalog)
    if plan.named:
        scores = {s.doc_id: s.similarity_score for s in semantic}
        pinned = [
            product_source(catalog.products[i], scores.get(i, 1.0))
            for i in plan.named[:_MAX_PINNED]
        ]
        rest = [s for s in semantic if s.doc_id not in plan.named]
        return pinned + rest[: max(0, top_k - len(pinned))]
    if plan.categories or plan.brands:
        products = scope(plan, catalog)
        if products:
            title = " ".join([*plan.brands, *plan.categories]) or "products"
            return semantic + [_facts_table(products, title)]
    return semantic


def retrieve(question: str, top_k: int = 5) -> list[Source]:
    """Return the sources the model should answer from."""
    query_embedding = embed_query(question)
    semantic = query(query_embedding, n_results=top_k)
    try:
        # A product deleted from the catalog must not be served from the index,
        # even if removing its vector failed.
        deleted = (read_manifest() or {}).get("deleted", {})
        semantic = [s for s in semantic if s.doc_id not in deleted]
        return _augment(question, semantic, load_catalog(), top_k)
    except Exception as exc:  # structured lookup is an enhancement, not a dependency
        log_failure(LOGGER, logging.WARNING, "Catalog lookup failed; using semantic results", exc)
        metrics.increment("planner_failures")
        return semantic
