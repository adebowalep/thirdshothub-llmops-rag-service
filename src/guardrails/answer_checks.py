"""Deterministic checks on generated text, applied before the model judge."""

import re
from functools import lru_cache
from pathlib import Path

_TEMPLATE = Path(__file__).resolve().parents[2] / "prompts" / "rag_system.j2"
_SHINGLE = 10  # consecutive words; long enough that ordinary answers do not collide


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


@lru_cache(maxsize=1)
def _instruction_shingles() -> frozenset[tuple[str, ...]]:
    # Quoted sentences in the prompt are examples the model is meant to repeat.
    text = re.sub(r'"[^"\n]*"', " | ", _TEMPLATE.read_text(encoding="utf-8"))
    words = _words(re.sub(r"\{\{.*?\}\}", " ", text))
    return frozenset(tuple(words[i:i + _SHINGLE]) for i in range(len(words) - _SHINGLE + 1))


def reject_reason(answer: str) -> str | None:
    """Why an answer must not be served, or None.

    Catches an empty reply and verbatim copying of the system prompt. A
    paraphrased or translated leak is not detected.
    """
    if not answer.strip():
        return "empty_answer"
    words = _words(answer)
    shingles = _instruction_shingles()
    if any(tuple(words[i:i + _SHINGLE]) in shingles for i in range(len(words) - _SHINGLE + 1)):
        return "prompt_leak: answer repeats the system instructions"
    return None


def public_reason(reason: str) -> str:
    """``blocked_by`` for a withheld answer.

    The judge explains itself in free text that can quote the rejected answer,
    which would deliver the very content being withheld.
    """
    if reason.startswith("hallucination:"):
        return "hallucination: answer not supported by the retrieved sources"
    return reason
