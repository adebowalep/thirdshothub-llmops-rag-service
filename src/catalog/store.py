"""The authoritative list of products the service currently knows about.

Ingestion records every indexed product in a manifest file. Until that file
exists (a fresh checkout, tests), the committed ``data/products`` directory is
the catalog. Structured answers and cache validity are both based on this, so
they follow updates and deletions without reading the vector index.
"""

import hashlib
import json
import logging
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from src.config import settings

LOGGER = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: tuple[tuple, "Catalog"] | None = None


@dataclass(frozen=True)
class Catalog:
    products: dict[str, dict]
    version: str

    def values(self) -> list[dict]:
        return [self.products[key] for key in sorted(self.products)]


def product_hash(product: dict) -> str:
    canonical = json.dumps(product, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _version(products: dict[str, dict]) -> str:
    joined = "".join(f"{key}:{product_hash(products[key])};" for key in sorted(products))
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


def read_directory(directory: Path) -> dict[str, dict]:
    """Products from ``*.json`` files; unreadable files are skipped and logged."""
    products: dict[str, dict] = {}
    for path in sorted(Path(directory).glob("*.json")):
        try:
            product = json.loads(path.read_text(encoding="utf-8"))
            products[product["product_id"]] = product
        except (OSError, ValueError, KeyError, TypeError) as exc:
            LOGGER.warning("Skipping unreadable catalog file %s: %s", path.name, exc)
    return products


def read_manifest(path: Path | None = None) -> dict | None:
    """The manifest dict, or None when it does not exist or cannot be read."""
    path = Path(path or settings.catalog_manifest_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        LOGGER.error("Catalog manifest %s is unreadable: %s", path, exc)
        return None
    return data if isinstance(data, dict) and "products" in data else None


def write_manifest(manifest: dict, path: Path | None = None) -> None:
    """Replace the manifest atomically, so a crash leaves the old or the new one."""
    path = Path(path or settings.catalog_manifest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=1)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _signature() -> tuple:
    manifest = Path(settings.catalog_manifest_path)
    if manifest.exists():
        stat = manifest.stat()
        return ("manifest", str(manifest), stat.st_mtime_ns, stat.st_size)
    directory = Path(settings.catalog_dir)
    files = sorted(directory.glob("*.json")) if directory.is_dir() else []
    return ("directory", str(directory), tuple((f.name, f.stat().st_mtime_ns) for f in files))


def load_catalog() -> Catalog:
    """Current catalog, re-read only when the underlying files change."""
    global _cache
    with _lock:
        signature = _signature()
        if _cache and _cache[0] == signature:
            return _cache[1]
        manifest = read_manifest()
        if manifest is not None:
            products = {key: entry["product"] for key, entry in manifest["products"].items()}
        else:
            products = read_directory(Path(settings.catalog_dir))
        catalog = Catalog(products=products, version=_version(products))
        _cache = (signature, catalog)
        return catalog
