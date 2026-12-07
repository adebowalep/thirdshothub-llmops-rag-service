"""End-to-end RAG flow: retrieve -> prompt -> generate -> respond."""

from src.config import settings
from src.models import QueryResponse
from src.rag.generator import generate
from src.rag.retriever import retrieve
from src.spans import span


def run_pipeline(
    question: str, model: str | None = None, top_k: int = 5
) -> QueryResponse:
    """Run the full RAG pipeline and return a structured QueryResponse."""
    chosen_model = model or settings.model_complex
    with span("retrieval", **{"rag.top_k": top_k}) as current:
        sources = retrieve(question, top_k=top_k)
        current.set_attribute("retrieval.doc_ids", ",".join(s.doc_id for s in sources))
    with span("generation", **{"llm.model_name": chosen_model}) as current:
        answer, usage, cost = generate(question, sources, chosen_model)
        current.set_attribute("llm.token_count.prompt", usage.prompt_tokens)
        current.set_attribute("llm.token_count.completion", usage.completion_tokens)
    confidence = (
        sum(s.similarity_score for s in sources) / len(sources) if sources else 0.0
    )
    return QueryResponse(
        answer=answer,
        sources=sources,
        confidence=confidence,
        model=chosen_model,
        tokens=usage,
        cost_usd=cost,
    )
