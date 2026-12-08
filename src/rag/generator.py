"""Generate an answer using OpenAI chat completions with retrieved context.

The system prompt template lives at ``prompts/rag_system.j2`` — including
the ``<<<BEGIN_CONTEXT>>>`` / ``<<<END_CONTEXT>>>`` markers that mitigate
indirect prompt injection from poisoned retrieval. Edit that file to
change tone, response constraints, or the citation style; this module
just renders it.
"""

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from openai import OpenAI

from src.config import settings
from src.models import Source, TokenUsage
from src.pricing import compute_cost

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
# Prompts are plaintext sent to the LLM, not HTML; HTML-escaping would
# corrupt characters like '{' and '&'. State the choice explicitly so a
# future reuse of this Environment for HTML rendering doesn't silently
# inherit unsafe behavior.
_env = Environment(
    loader=FileSystemLoader(_PROMPTS_DIR),
    keep_trailing_newline=True,
    autoescape=False,
)

_client = OpenAI(
    api_key=settings.openai_api_key,
    base_url=settings.openai_base_url or None,
    timeout=settings.openai_timeout_s,
)


# Catalog text is untrusted (anything dropped in data/inbox is indexed). A
# chunk containing the closing marker would otherwise end the data block early.
_CONTEXT_MARKER = re.compile(r"<{2,}\s*/?\s*(?:BEGIN|END)[_ ]CONTEXT\s*>{2,}", re.IGNORECASE)


def render_system_prompt(sources: list[Source]) -> str:
    """Render the rag_system.j2 template with retrieved chunks as context."""
    contexts = "\n\n".join(
        f"[{s.doc_id}] {_CONTEXT_MARKER.sub('[marker removed]', s.chunk_text)}"
        for s in sources
    )
    template = _env.get_template("rag_system.j2")
    return template.render(contexts=contexts)


@lru_cache(maxsize=1)
def prompt_version() -> str:
    """Short hash of the prompt templates, recorded on each request trace."""
    digest = hashlib.sha256()
    for path in sorted(_PROMPTS_DIR.glob("*.j2")):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def completion_limit() -> dict:
    """Optional cap on generated tokens, which bounds the cost of one answer."""
    limit = settings.max_completion_tokens
    return {"max_completion_tokens": limit} if limit > 0 else {}


def generate(
    question: str, sources: list[Source], model: str
) -> tuple[str, TokenUsage, float]:
    """Call OpenAI chat completions and return (answer, token_usage, cost_usd)."""
    system_prompt = render_system_prompt(sources)
    response = _client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
        ],
        **completion_limit(),
    )
    answer = response.choices[0].message.content or ""
    usage = TokenUsage(
        prompt_tokens=response.usage.prompt_tokens,
        completion_tokens=response.usage.completion_tokens,
    )
    cost = compute_cost(model, usage)
    return answer, usage, cost
