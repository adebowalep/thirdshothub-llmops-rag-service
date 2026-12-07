"""Structured access to the product catalog: loading, query planning, exact answers."""

from src.catalog.answer import answer_from_catalog
from src.catalog.planner import Plan, plan_query
from src.catalog.store import Catalog, load_catalog

__all__ = ["Catalog", "Plan", "answer_from_catalog", "load_catalog", "plan_query"]
