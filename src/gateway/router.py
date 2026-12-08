"""Tiered model routing — classify, dispatch to mini or 4o, log cost.

This is the integration hub: classify → choose model → run traced
pipeline → log per-request cost. Deliverable #3 of the project proposal
(measurable savings from tiered routing) is realised here.
"""

import logging

from src import metrics
from src.catalog import answer_from_catalog, load_catalog, plan_query
from src.config import settings
from src.cost.tracker import log_request
from src.gateway.classifier import QueryType, classify
from src.models import QueryResponse, Source, TokenUsage
from src.rag.retriever import FACTS_PREFIX, product_source
from src.spans import span
from src.tracing import traced_pipeline
from src.safe_log import log_failure

LOGGER = logging.getLogger(__name__)
CATALOG_MODEL = "catalog"


def catalog_response(question: str) -> QueryResponse | None:
    """Answer list, filter, superlative and comparison questions exactly.

    No model or embedding is called. Returns None for every other question.
    """
    if not settings.structured_answers:
        return None
    try:
        catalog = load_catalog()
        result = answer_from_catalog(plan_query(question, catalog), catalog)
    except Exception as exc:  # fall back to the model rather than fail the request
        log_failure(LOGGER, logging.WARNING, "Catalog answer failed; using the model", exc)
        metrics.increment("planner_failures")
        return None
    if result is None:
        return None
    sources = [product_source(catalog.products[i]) for i in result.product_ids]
    if result.evidence:
        sources.append(Source(
            doc_id=f"{FACTS_PREFIX}{result.evidence_title}",
            chunk_text=result.evidence,
            similarity_score=0.0,
        ))
    usage = TokenUsage(prompt_tokens=0, completion_tokens=0)
    log_request(CATALOG_MODEL, usage, 0.0, "catalog")
    metrics.increment("catalog_answers")
    return QueryResponse(
        answer=result.text,
        sources=sources,
        confidence=1.0,
        model=CATALOG_MODEL,
        tokens=usage,
        cost_usd=0.0,
    )


def select_model(query_type: QueryType) -> str:
    """Map a query type to the configured model name."""
    if query_type == "budget" and settings.model_budget:
        return settings.model_budget
    if query_type in ("simple", "budget"):
        return settings.model_simple
    return settings.model_complex


def route_query(question: str, top_k: int = 5) -> QueryResponse:
    """Full request flow: classify, dispatch, trace, log."""
    with span("classification") as current:
        query_type = classify(question)
        model = select_model(query_type)
        current.set_attribute("routing.classification", query_type)
        current.set_attribute("routing.model", model)
    response = traced_pipeline(question, model=model, top_k=top_k)
    with span("cost_logging"):
        log_request(model, response.tokens, response.cost_usd, query_type)
    return response
