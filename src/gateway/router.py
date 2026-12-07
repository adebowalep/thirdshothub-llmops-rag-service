"""Tiered model routing — classify, dispatch to mini or 4o, log cost.

This is the integration hub: classify → choose model → run traced
pipeline → log per-request cost. Deliverable #3 of the project proposal
(measurable savings from tiered routing) is realised here.
"""

from src.config import settings
from src.cost.tracker import log_request
from src.gateway.classifier import QueryType, classify
from src.models import QueryResponse
from src.spans import span
from src.tracing import traced_pipeline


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
