"""Bootstrap the product corpus into Chroma.

Usage:
    uv run python scripts/load_data.py
    # or: make load-data

Rebuilds the index from the catalog manifest, so products added through the
inbox survive and deleted ones stay deleted. A product file edited after its
last ingestion wins over the manifest.
"""

import json
import time
from pathlib import Path

from src.catalog.store import product_hash, read_directory, write_manifest
from src.config import settings
from src.ingestion.sync import load_state
from src.vectordb.chunker import chunk_product
from src.vectordb.embedder import embed
from src.vectordb.store import add


def main() -> None:
    state = load_state()
    directory = Path(settings.catalog_dir)
    files = {}
    for path in directory.glob("*.json"):
        files[json.loads(path.read_text())["product_id"]] = path
    for key, product in read_directory(directory).items():
        if key in state["deleted"]:
            print(f"Skipping {key}: deleted by a delete event.")
            continue
        entry = state["products"].get(key)
        if entry and entry["hash"] == product_hash(product):
            continue
        if entry and entry["updated_at"] >= files[key].stat().st_mtime:
            continue  # updated through the inbox since the file changed
        state["products"][key] = {
            "hash": product_hash(product), "product": product,
            "updated_at": time.time(), "source": "catalog",
        }

    products = [entry["product"] for _, entry in sorted(state["products"].items())]
    print(f"Loading {len(products)} products into Chroma...")
    chunks = [chunk for product in products for chunk in chunk_product(product)]
    texts = [c["text"] for c in chunks]
    ids = [c["metadata"]["product_id"] for c in chunks]
    add(documents=texts, embeddings=embed(texts), metadatas=[c["metadata"] for c in chunks], ids=ids)
    write_manifest(state)

    print(f"Done — {len(ids)} chunks upserted.")


if __name__ == "__main__":
    main()
