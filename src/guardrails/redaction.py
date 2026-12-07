"""Structural PII redaction for text leaving the service.

Only the high-precision regex patterns are applied to output. The NER model
used on questions is deliberately not run over answers: product names such as
"Ben Johns" look like person names and would be destroyed. So names and postal
addresses in an answer are *not* caught here.
"""

import re

from src.guardrails.input_guards import detect_pii
from src.models import QueryResponse

# A word that may belong to a PII value spanning several words: anything with a
# digit (phone and card groups), a short capitals group (IBAN bank code), or
# bare punctuation such as "-" or "(".
_CONTINUABLE = re.compile(r"\S*\d\S*|[A-Z]{1,4}|[^A-Za-z0-9\s]+")
_COMPLETE_WORD = re.compile(r"(\S+)\s+")


def redact_text(text: str) -> tuple[str, list[str]]:
    """Return ``(redacted_text, kinds_found)``."""
    return detect_pii(text)


def redact_response(response: QueryResponse) -> tuple[QueryResponse, list[str]]:
    """Redact the answer and the source text returned to the caller."""
    answer, kinds = redact_text(response.answer)
    found = set(kinds)
    sources = []
    for source in response.sources:
        text, source_kinds = redact_text(source.chunk_text)
        found.update(source_kinds)
        sources.append(source.model_copy(update={"chunk_text": text}) if source_kinds else source)
    if not found:
        return response, []
    return response.model_copy(update={"answer": answer, "sources": sources}), sorted(found)


class StreamRedactor:
    """Redact a token stream without releasing half of a PII value.

    The unfinished last word is always held back, as are trailing words that
    could be the start of a multi-word value. Ordinary prose therefore lags by
    about one word.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self.kinds: set[str] = set()

    def _release(self, upto: int) -> str:
        ready, self._buffer = self._buffer[:upto], self._buffer[upto:]
        cleaned, kinds = redact_text(ready)
        self.kinds.update(kinds)
        return cleaned

    def feed(self, delta: str) -> str:
        self._buffer += delta
        cut = 0
        for word in _COMPLETE_WORD.finditer(self._buffer):
            if not _CONTINUABLE.fullmatch(word.group(1)):
                cut = word.end()
        return self._release(cut) if cut else ""

    def flush(self) -> str:
        return self._release(len(self._buffer)) if self._buffer else ""
