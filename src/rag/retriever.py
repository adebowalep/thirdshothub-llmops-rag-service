"""Retrieve relevant document chunks from the vector store."""

from src.config import settings
from src.models import Source
from src.rag.category import infer_category
from src.vectordb import embed_query, query


def retrieve(question: str, top_k: int = 5) -> list[Source]:
    """Embed the question and return the top-k most similar product chunks."""
    query_embedding = embed_query(question)
    if settings.retrieval_category_filter:
        if category := infer_category(question):
            return query(query_embedding, n_results=top_k, where={"category": category})
    return query(query_embedding, n_results=top_k)
