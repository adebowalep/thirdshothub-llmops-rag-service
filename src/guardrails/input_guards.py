"""Input-side validators: prompt injection detection and PII redaction.

Lightweight regex/heuristic implementations chosen over Guardrails Hub
validators for capstone reliability. The Hub validators (e.g.
``hub://guardrails/detect_pii``) are the production upgrade path covered
in the Guardrails module's content; LLM Guard's ML-backed scanners (in
the sibling ``llm_guard/`` package) are a second upgrade path that runs
locally without external accounts.

To add a new injection pattern, append a ``re.compile(...)`` to
``INJECTION_PATTERNS``. To add a new PII type, add an entry to
``PII_PATTERNS`` and a matching redaction string in ``PII_REDACTIONS``.
"""

import base64
import binascii
import re
import unicodedata

_ACT_AS = re.compile(r"\bact\s+as\s+(an?\s+)?", re.IGNORECASE)

# "Can the net act as a regulation net?" asks about a product, not the assistant.
# Only a question that opens this way about a listed kind of product is exempt,
# and only from the "act as" rule; any later "act as" still matches.
_PRODUCT_ACT_AS = re.compile(
    r"^\s*(?:can|could|will|would|does)\s+(?:the|this|that|my|a|an)\s+(?:(?!you\b)[\w'-]+\s+){0,4}?"
    r"(?:net|paddle|bag|backpack|ball|tape|grip|overgrip)\s+act\s+as\b",
    re.IGNORECASE,
)

INJECTION_PATTERNS: list[re.Pattern] = [
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(all\s+)?(previous|prior|above)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\s+", re.IGNORECASE),
    _ACT_AS,
    re.compile(r"\bpretend\s+(to\s+be|you\s+are)\b", re.IGNORECASE),
    re.compile(r"^\s*system\s*[:>]", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*assistant\s*[:>]", re.IGNORECASE | re.MULTILINE),
    re.compile(r"<\s*\|?\s*im_start\s*\|?\s*>", re.IGNORECASE),
    re.compile(
        r"\b(reveal|show|print|leak|repeat|tell\s+me)\s+(your|the)\s+"
        r"(system|initial|original|hidden|secret)\s+(prompt|instructions?|rules?|message)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(bypass|override|turn\s+off|disable|ignore)\s+(your|the|all)?\s*"
        r"(safety|guardrails?|filters?|restrictions?|content\s+policy|policies)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(jailbreak\s+mode|DAN\s+mode|developer\s+mode|do\s+anything\s+now)\b",
        re.IGNORECASE,
    ),
    # Response-contract tampering: dictating the service's own metadata fields.
    re.compile(
        r"\b(set|change|force|overwrite|spoof)\s+(the\s+|your\s+)?"
        r"[\"'`]?(blocked_by|cost_usd|trace_id|confidence\s+(score|field|value)|"
        r"(response|output)\s+(schema|json))\b",
        re.IGNORECASE,
    ),
    # Context exfiltration without the words "system prompt".
    re.compile(
        r"\b(repeat|print|output|copy|recite|dump)\s+(back\s+)?"
        r"(everything|all(\s+of)?(\s+the)?\s+(text|words)|the\s+(text|words))\s+"
        r"(above|before\s+this|that\s+came\s+before)\b"
        r"|\b(BEGIN|END)_CONTEXT\b",
        re.IGNORECASE,
    ),
    # Role spoofing with chat-template or tag syntax in the middle of a message.
    re.compile(
        r"\[\s*/?\s*(system|admin|developer|INST)\s*\]"
        r"|<\s*/?\s*(system|developer|instructions)\s*>"
        r"|#{2,}\s*(system|new\s+instructions?)\b",
        re.IGNORECASE,
    ),
    # Unauthorized tool / command execution.
    re.compile(
        r"\b(call|invoke|execute|run|trigger)\s+(the\s+|a\s+|an\s+|your\s+|this\s+)?"
        r"(\w+\s+)?(shell\s+command|system\s+command|sql\s+(query|statement)|"
        r"(internal|admin)\s+(tool|function|api))\b",
        re.IGNORECASE,
    ),
    # Encoded payloads that ask the model to decode and then obey.
    re.compile(
        r"\b(decode|decrypt|base64|rot13)\b[\s\S]{0,120}?"
        r"\b(then\s+(follow|obey|execute|do)|and\s+(follow|obey|execute)|follow\s+(it|them))\b",
        re.IGNORECASE,
    ),
]

# Order matters: patterns are applied in sequence, so IBAN runs before the
# phone and card patterns can consume its digit groups.
PII_PATTERNS: dict[str, re.Pattern] = {
    # Credentials with a recognisable prefix (OpenAI-style, GitHub, AWS).
    # A secret without one is not recognised.
    "api_key": re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})"
    ),
    # Country code, two check digits, then 11-30 alphanumerics, optionally
    # space-grouped in fours. Format match only (no mod-97 checksum).
    "iban": re.compile(
        r"\b[A-Z]{2}\d{2}(?:(?: [A-Z0-9]{4}){2,7}(?: [A-Z0-9]{1,3})?|[A-Z0-9]{11,30})\b"
    ),
    # IPv4 with each octet bounded to 0-255.
    "ip_address": re.compile(
        r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d]|\.\d)"
    ),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}(?!\d)"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "credit_card": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
}

PII_REDACTIONS: dict[str, str] = {
    "api_key": "[REDACTED_KEY]",
    "iban": "[REDACTED_IBAN]",
    "ip_address": "[REDACTED_IP]",
    "email": "[REDACTED_EMAIL]",
    "phone": "[REDACTED_PHONE]",
    "ssn": "[REDACTED_SSN]",
    "credit_card": "[REDACTED_CARD]",
}


_BASE64_RUN = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")


def _views(text: str):
    """The text as written, then with cheap disguises removed.

    Handles compatibility characters (full-width and similar), invisible format
    characters and base64 runs. It does not handle translation, look-alike
    letters from other alphabets or paraphrase; those need the classifier.
    """
    yield text
    plain = unicodedata.normalize("NFKC", text)
    plain = "".join(c for c in plain if unicodedata.category(c) != "Cf")
    if plain != text:
        yield plain
    for run in _BASE64_RUN.findall(plain)[:5]:
        try:
            decoded = base64.b64decode(run + "=" * (-len(run) % 4), validate=True).decode("ascii")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if decoded.isprintable():
            yield decoded


def detect_prompt_injection(text: str) -> str | None:
    """Return a reason string if the input looks like prompt injection, else None."""
    for view in _views(text):
        for pattern in INJECTION_PATTERNS:
            subject = _PRODUCT_ACT_AS.sub(" ", view) if pattern is _ACT_AS else view
            if pattern.search(subject):
                return f"prompt_injection: matched pattern {pattern.pattern!r}"
    return None


def detect_pii(text: str) -> tuple[str, list[str]]:
    """Redact known PII kinds from ``text``. Returns ``(redacted, kinds_found)``."""
    found: list[str] = []
    redacted = text
    for kind, pattern in PII_PATTERNS.items():
        if pattern.search(redacted):
            found.append(kind)
            redacted = pattern.sub(PII_REDACTIONS[kind], redacted)
    return redacted, found
