"""Semantic cache (Chroma collection) — implements the Semantic Caching module."""

from src.cache.semantic import (
    COLLECTION_NAME,
    KEY_PREFIX,
    clear,
    ensure_index,
    lookup,
    store,
)


def __getattr__(name: str):
    """Load ``cached_route_query`` on first use (PEP 562).

    The wrapper imports the gateway, which builds the app and starts the
    ingestion wiring. Importing it eagerly would create a cycle for the
    watcher, which only needs ``src.cache.semantic``.
    """
    if name == "cached_route_query":
        from src.cache.wrapper import cached_route_query

        return cached_route_query
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "COLLECTION_NAME",
    "KEY_PREFIX",
    "ensure_index",
    "lookup",
    "store",
    "clear",
    "cached_route_query",
]
