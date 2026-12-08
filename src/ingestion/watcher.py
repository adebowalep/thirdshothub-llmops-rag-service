"""Watch ``data/inbox/`` for new product JSONs, ingest them into Chroma.

In the RAGOps module, this watcher replaces the cloud Lambda+S3 design
from earlier drafts — same idea (event-driven knowledge-base
maintenance), no AWS dependency.

Edge cases handled:
- Partial writes: ``_wait_for_stable`` polls until the file's size and
  mtime stop changing.
- Malformed JSON or schema violations: file moves to ``failed/`` and a
  sibling ``.error.txt`` records why.
- Duplicate events: an unchanged product is not re-embedded.
- Updates: a new file for an existing ``product_id`` replaces it; an invalid
  update is quarantined and the previous version stays.
- Deletions: only through an explicit event file,
  ``{"action": "delete", "product_id": "..."}``. Removing a file from the
  inbox deletes nothing.
- Files that arrived while the service was down are processed at start-up.

To require a new field on incoming product JSONs, add it to
``REQUIRED_FIELDS`` (and to ``FIELD_MAX_LENGTHS`` if it's a string with
a sensible cap). To raise or lower the file-size cap, edit
``MAX_FILE_BYTES``. The chunking strategy lives in
``src.vectordb.chunker.chunk_product`` — change that if a product
should produce more than one chunk.
"""

import json
import logging
import math
import shutil
import time
from pathlib import Path
from threading import Event

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from src.cache.semantic import clear as clear_answer_cache
from src.catalog.store import read_manifest
from src.ingestion.sync import delete_product, upsert_product
from src.vectordb import add, delete, embed, get_collection

logger = logging.getLogger(__name__)

REQUIRED_FIELDS: set[str] = {
    "product_id",
    "name",
    "category",
    "brand",
    "price",
    "description",
    "specifications",
    "care_instructions",
}

# File-size and per-field caps. Product JSONs are small in practice; these
# ceilings exist so a single hostile or accidental file can't OOM the
# watcher process or flood the embeddings API with multi-megabyte text.
MAX_FILE_BYTES = 256 * 1024  # 256 KB

FIELD_MAX_LENGTHS: dict[str, int] = {
    "product_id": 64,
    "name": 200,
    "category": 64,
    "brand": 64,
    "description": 4000,
    "care_instructions": 2000,
}


def validate_product(product: dict) -> str | None:
    """Return None if ``product`` matches the schema, else a reason string."""
    if not isinstance(product, dict):
        return "product is not a JSON object"
    missing = REQUIRED_FIELDS - set(product.keys())
    if missing:
        return f"missing required fields: {sorted(missing)}"
    price = product["price"]
    # bool is an int subclass, so exclude it explicitly. A non-numeric price
    # would otherwise crash the chunker's ``:.2f`` format and leave the file
    # in the inbox with no .error.txt.
    if (
        isinstance(price, bool)
        or not isinstance(price, (int, float))
        or not math.isfinite(price)
        or price <= 0
    ):
        return f"price must be a positive number, got {price!r}"
    for field in ("product_id", "name", "category", "brand", "description"):
        if not isinstance(product[field], str) or not product[field].strip():
            return f"{field} must be a non-empty string"
    if not isinstance(product["specifications"], dict):
        return "specifications must be an object"
    for field, limit in FIELD_MAX_LENGTHS.items():
        value = product.get(field)
        if isinstance(value, str) and len(value) > limit:
            return f"{field} exceeds {limit}-character limit ({len(value)} chars)"
    return None


_DELETE_KEYS = {"action", "product_id", "reason"}


def is_indexed(product_id: str) -> bool:
    return product_id in get_collection().get(ids=[product_id])["ids"]


def _handle_delete(event: dict) -> tuple[str | None, str | None]:
    """Return ``(product_id, None)`` or ``(None, reason it was rejected)``."""
    if event["action"] != "delete":
        return None, f"unknown action {event['action']!r}"
    if extra := set(event) - _DELETE_KEYS:
        return None, f"a delete event may not carry other fields: {sorted(extra)}"
    product_id = event.get("product_id")
    if not isinstance(product_id, str) or not product_id.strip():
        return None, "product_id must be a non-empty string"
    status = delete_product(
        product_id, delete=delete, clear_cache=clear_answer_cache, indexed=is_indexed
    )
    if status == "not_found":
        return None, f"cannot delete unknown product_id {product_id!r}"
    logger.info("Delete %s: %s", product_id, status)
    return product_id, None


def _wait_for_stable(
    path: Path, debounce_s: float = 0.5, timeout_s: float = 5.0
) -> None:
    """Poll until ``path`` size+mtime are unchanged across two reads."""
    deadline = time.monotonic() + timeout_s
    last: tuple[int, float] | None = None
    while time.monotonic() < deadline:
        try:
            stat = path.stat()
        except FileNotFoundError:
            return
        current = (stat.st_size, stat.st_mtime)
        if last == current:
            return
        last = current
        time.sleep(debounce_s)


def _quarantine(path: Path, failed_dir: Path, reason: str) -> Path:
    """Move ``path`` to ``failed_dir/`` with a sibling ``.error.txt``."""
    failed_dir.mkdir(parents=True, exist_ok=True)
    destination = failed_dir / path.name
    shutil.move(str(path), destination)
    destination.with_suffix(destination.suffix + ".error.txt").write_text(reason)
    logger.warning("Quarantined %s: %s", path.name, reason)
    return destination


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _instruction_like(product: dict) -> str | None:
    """Reject catalog text written to steer the model.

    Catalog text is placed in the prompt and shown to the judge, so a product
    file is untrusted input. This catches known phrasings only; the prompt's
    data markers remain the other line of defence.
    """
    # Imported here: ``src.guardrails`` pulls in the gateway, which imports this
    # package, so a module-level import is circular.
    from src.guardrails.input_guards import detect_prompt_injection

    for text in _strings(product):
        if detect_prompt_injection(text):
            return "rejected: a field contains instruction-like text (possible prompt injection)"
    return None


def ingest_file(
    path: Path,
    *,
    failed_dir: Path,
    debounce_s: float = 0.5,
) -> str | None:
    """Apply one inbox file: a product to add or update, or a delete event.

    Returns the affected ``product_id`` on success, or None on failure
    (the file is moved to ``failed_dir/`` and the reason logged).
    """
    if path.suffix != ".json":
        return None  # Editor swap files etc — silently skip

    _wait_for_stable(path, debounce_s=debounce_s)

    try:
        size = path.stat().st_size
    except FileNotFoundError:
        # Race: file deleted between event and stat; nothing to do.
        return None
    if size > MAX_FILE_BYTES:
        _quarantine(
            path,
            failed_dir,
            f"file exceeds {MAX_FILE_BYTES}-byte limit ({size} bytes)",
        )
        return None

    try:
        product = json.loads(path.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        _quarantine(path, failed_dir, f"invalid JSON: {exc}")
        return None
    except FileNotFoundError:
        # Race: file deleted between stat and read; nothing to do.
        return None

    if isinstance(product, dict) and "action" in product:
        product_id, reason = _handle_delete(product)
        if reason:
            _quarantine(path, failed_dir, reason)
        return product_id

    if reason := validate_product(product) or _instruction_like(product):
        _quarantine(path, failed_dir, reason)
        return None

    status = upsert_product(
        product, embed=embed, add=add, clear_cache=clear_answer_cache, indexed=is_indexed
    )
    logger.info("Ingested %s (%s)", product["product_id"], status)
    return product["product_id"]


def sweep_inbox(inbox_dir: Path, failed_dir: Path) -> int:
    """Apply files that are newer than what the manifest already records.

    Covers files dropped while the service was stopped and ingestion that was
    interrupted. Oldest first, so the latest version wins. An old file cannot
    undo a newer update or deletion.
    """
    applied = 0
    for path in sorted(Path(inbox_dir).glob("*.json"), key=lambda p: (p.stat().st_mtime, p.name)):
        manifest = read_manifest() or {}
        try:
            product_id = json.loads(path.read_text())["product_id"]
            recorded = max(
                manifest.get("products", {}).get(product_id, {}).get("updated_at", 0.0),
                manifest.get("deleted", {}).get(product_id, 0.0),
            )
            if path.stat().st_mtime <= recorded:
                continue
        except (OSError, ValueError, KeyError, TypeError):
            pass  # ingest_file reports and quarantines it
        try:
            applied += ingest_file(path, failed_dir=failed_dir, debounce_s=0) is not None
        except Exception:
            logger.exception("Unhandled error ingesting %s", path)
    return applied


class IngestionHandler(FileSystemEventHandler):
    """Routes filesystem events to ``ingest_file``."""

    def __init__(self, failed_dir: Path, debounce_s: float = 0.5) -> None:
        super().__init__()
        self._failed_dir = failed_dir
        self._debounce_s = debounce_s

    def _handle(self, src_path: str) -> None:
        path = Path(src_path)
        try:
            ingest_file(
                path,
                failed_dir=self._failed_dir,
                debounce_s=self._debounce_s,
            )
        except Exception:
            logger.exception("Unhandled error ingesting %s", src_path)

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle(event.src_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        # A file overwritten in place. Repeated events are no-ops.
        if not event.is_directory:
            self._handle(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._handle(event.dest_path)


def start_observer(
    inbox_dir: Path,
    *,
    failed_dir: Path | None = None,
    debounce_s: float = 0.5,
) -> Observer:
    """Start a watchdog ``Observer`` on ``inbox_dir`` and return it (non-blocking).

    Used by the FastAPI lifespan so the watcher runs in the same process
    as the ``/query`` route. Running both in one process is what keeps
    ``chromadb.PersistentClient``'s in-memory HNSW segment consistent —
    a separately-spawned watcher would update SQLite on disk but the
    server's cached segment wouldn't see new entries until restart.

    The caller is responsible for ``observer.stop()`` + ``observer.join()``
    on shutdown.
    """
    inbox_dir = Path(inbox_dir)
    inbox_dir.mkdir(parents=True, exist_ok=True)
    failed_dir = Path(failed_dir) if failed_dir else inbox_dir / "failed"

    handler = IngestionHandler(failed_dir=failed_dir, debounce_s=debounce_s)
    observer = Observer()
    observer.schedule(handler, str(inbox_dir), recursive=False)
    observer.start()
    logger.info("Watching %s for new product JSONs", inbox_dir)
    sweep_inbox(inbox_dir, failed_dir)
    return observer


def start_watcher(
    inbox_dir: Path,
    *,
    failed_dir: Path | None = None,
    debounce_s: float = 0.5,
    stop_event: Event | None = None,
) -> None:
    """Watch ``inbox_dir`` until ``stop_event`` is set (or KeyboardInterrupt).

    Thin blocking wrapper around :func:`start_observer` for the CLI in
    ``scripts/start_watcher.py``. Inside the FastAPI process, prefer
    ``start_observer`` directly so the lifespan owns the shutdown.
    """
    observer = start_observer(
        inbox_dir, failed_dir=failed_dir, debounce_s=debounce_s
    )
    stop_event = stop_event or Event()
    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        observer.stop()
        observer.join()
        logger.info("Watcher stopped")
