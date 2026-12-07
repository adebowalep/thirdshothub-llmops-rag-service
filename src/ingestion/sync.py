"""Keep the vector index and the catalog manifest in step.

Guarantees:

- **Duplicates** are no-ops: an unchanged, already indexed product is not
  re-embedded.
- **Updates** change nothing until the new vector is stored. If embedding or
  the index write fails, the previous version stays live.
- **Interrupted ingestion** is safe to repeat. The manifest is written last
  and replaced atomically.
- **Deletions** are recorded before the vector is removed, so a deleted
  product is never served even if the removal fails.

The index operations are passed in by the caller. Single process only: the
lock does not coordinate a second process writing the same files.
"""

import logging
import threading
import time
from typing import Callable

from src import metrics
from src.catalog.store import product_hash, read_directory, read_manifest, write_manifest
from src.config import settings
from src.vectordb import chunk_product

LOGGER = logging.getLogger(__name__)
_lock = threading.RLock()


def load_state() -> dict:
    """The manifest, seeded from the committed catalog on first use."""
    manifest = read_manifest()
    if manifest is None:
        seeded = read_directory(settings.catalog_dir)
        manifest = {
            "products": {
                key: {"hash": product_hash(p), "product": p, "updated_at": 0.0, "source": "catalog"}
                for key, p in seeded.items()
            }
        }
    manifest.setdefault("deleted", {})
    return manifest


def _clear(clear_cache: Callable[[], object]) -> None:
    try:
        clear_cache()
    except Exception:  # entries are also invalidated by catalog version
        LOGGER.warning("Could not clear the semantic cache", exc_info=True)


def upsert_product(
    product: dict, *, embed: Callable, add: Callable, clear_cache: Callable,
    indexed: Callable[[str], bool], source: str = "inbox",
) -> str:
    """Return "added", "updated" or "unchanged"."""
    product_id = product["product_id"]
    digest = product_hash(product)
    with _lock:
        state = load_state()
        entry = state["products"].get(product_id)
        if entry and entry["hash"] == digest and indexed(product_id):
            metrics.increment("ingest_duplicates")
            return "unchanged"
        chunks = chunk_product(product)
        texts = [c["text"] for c in chunks]
        add(
            documents=texts,
            embeddings=embed(texts),
            metadatas=[c["metadata"] for c in chunks],
            ids=[c["metadata"]["product_id"] for c in chunks],
        )
        state["products"][product_id] = {
            "hash": digest,
            "product": product,
            "updated_at": time.time(),
            # Where the product first came from decides who may remove it.
            "source": entry.get("source", "catalog") if entry else source,
        }
        state["deleted"].pop(product_id, None)
        write_manifest(state)
        _clear(clear_cache)
    return "updated" if entry else "added"


def delete_product(
    product_id: str, *, delete: Callable, clear_cache: Callable,
    indexed: Callable[[str], bool],
) -> str:
    """Return "deleted", "already_deleted" or "not_found"."""
    with _lock:
        state = load_state()
        known = product_id in state["products"] or indexed(product_id)
        if not known:
            return "already_deleted" if product_id in state["deleted"] else "not_found"
        state["products"].pop(product_id, None)
        state["deleted"][product_id] = time.time()
        write_manifest(state)
        try:
            delete([product_id])
        except Exception:  # the tombstone already stops it being served
            LOGGER.error("Could not remove %s from the index", product_id, exc_info=True)
            metrics.increment("ingest_delete_failures")
        _clear(clear_cache)
    return "deleted"
