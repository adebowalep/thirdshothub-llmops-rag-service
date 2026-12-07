"""Make the index match the product files, including removals.

    python scripts/sync_catalog.py                 # show the plan, change nothing
    python scripts/sync_catalog.py --apply         # carry it out
    python scripts/sync_catalog.py --apply --force # allow a large deletion

The desired catalog is ``data/products`` plus product files in ``data/inbox``
(inbox versions win). Products first added through the inbox are never removed
here, because inbox files get tidied away: delete those with a delete event.
A file older than a deletion does not undo it. Deletions are refused when they could be a mistake: an
unreadable or invalid file, no products at all, or more than 20% of the index.
Stop the server first: the store does not synchronise between processes.
"""

import argparse
import json
import sys
from pathlib import Path

from src.cache.semantic import clear as clear_cache
from src.catalog.store import product_hash
from src.config import settings
from src.ingestion.sync import delete_product, load_state, upsert_product
from src.ingestion.watcher import is_indexed, validate_product
from src.vectordb import add, delete, embed, get_collection

MAX_DELETE_FRACTION = 0.2


def desired_products(
    directories: list[Path], tombstones: dict[str, float] | None = None
) -> tuple[dict[str, dict], list[str]]:
    products: dict[str, dict] = {}
    deleted: set[str] = set()
    errors: list[str] = []
    for directory in directories:
        seen: set[str] = set()
        for path in sorted(directory.glob("*.json"), key=lambda p: (p.stat().st_mtime, p.name)):
            try:
                product = json.loads(path.read_text())
            except (OSError, ValueError) as exc:
                errors.append(f"{path.name}: {exc}")
                continue
            if isinstance(product, dict) and product.get("action") == "delete":
                deleted.add(str(product.get("product_id")))
                continue
            if reason := validate_product(product):
                errors.append(f"{path.name}: {reason}")
                continue
            if path.stat().st_mtime <= (tombstones or {}).get(product["product_id"], float("-inf")):
                continue  # deleted after this file was written
            if product["product_id"] in seen and directory == directories[0]:
                errors.append(f"{path.name}: duplicate product_id {product['product_id']}")
            seen.add(product["product_id"])
            products[product["product_id"]] = product
            deleted.discard(product["product_id"])
    for product_id in deleted:
        products.pop(product_id, None)
    return products, errors


def make_plan(desired: dict, errors: list[str], current: set[str], state: dict, *, force: bool) -> dict:
    upserts = sorted(
        key for key, product in desired.items()
        if key not in current
        or state["products"].get(key, {}).get("hash") != product_hash(product)
    )
    kept = {k for k, v in state["products"].items() if v.get("source") == "inbox"}
    removals = sorted(current - set(desired) - kept)
    refusal = None
    if removals:
        if errors:
            refusal = "some files are unreadable or invalid, so their products cannot be identified"
        elif not desired:
            refusal = "no products were found; is the directory right?"
        elif len(removals) > MAX_DELETE_FRACTION * len(current) and not force:
            refusal = (
                f"{len(removals)} of {len(current)} products would be removed; "
                "re-run with --force if that is intended"
            )
    return {"upsert": upserts, "delete": removals, "refusal": refusal, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--inbox", default="data/inbox")
    args = parser.parse_args(argv)

    state = load_state()
    desired, errors = desired_products(
        [Path(settings.catalog_dir), Path(args.inbox)], state["deleted"]
    )
    current = set(get_collection().get()["ids"]) | set(state["products"])
    plan = make_plan(desired, errors, current, state, force=args.force)

    for error in plan["errors"]:
        print(f"invalid  {error}")
    for key in plan["upsert"]:
        print(f"upsert   {key}")
    for key in plan["delete"]:
        print(f"delete   {key}")
    if plan["refusal"]:
        print(f"Deletions refused: {plan['refusal']}.")
    if not args.apply:
        print("Dry run. Nothing changed; add --apply to carry this out.")
        return 0

    operations = {"clear_cache": clear_cache, "indexed": is_indexed}
    for key in plan["upsert"]:
        upsert_product(desired[key], embed=embed, add=add, source="catalog", **operations)
    if not plan["refusal"]:
        for key in plan["delete"]:
            delete_product(key, delete=delete, **operations)
    return 1 if plan["refusal"] else 0


if __name__ == "__main__":
    sys.exit(main())
