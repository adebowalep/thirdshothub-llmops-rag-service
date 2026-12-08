"""The result of checking one claim, and of checking a whole answer.

Nothing here keeps the answer's wording: a claim is described by its kind,
the catalog products and attribute involved, and text built from catalog
records, so results can be counted and logged.
"""

from dataclasses import dataclass

SUPPORTED = "SUPPORTED"
CONTRADICTED = "CONTRADICTED"
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class Claim:
    claim_id: str
    kind: str  # attribute, shape, category, comparison, superlative, listing, denial, count, commitment
    status: str
    product_ids: tuple[str, ...] = ()
    attribute: str = ""
    claimed: str = ""  # normalised value, e.g. "8.4 oz" or "max price"
    evidence: str = ""  # from catalog records
    reason_code: str = ""


@dataclass(frozen=True)
class Report:
    claims: tuple[Claim, ...] = ()
    # Every word of the answer was accounted for by a supported claim or plain filler.
    fully_covered: bool = False

    def with_status(self, status: str) -> list[Claim]:
        return [c for c in self.claims if c.status == status]

    @property
    def decision(self) -> str:
        """``contradicted``, ``commitment``, ``verified`` or ``defer`` (ask the judge)."""
        if self.with_status(CONTRADICTED):
            return "contradicted"
        if any(c.reason_code == "unsupported_commitment" for c in self.claims):
            return "commitment"
        if self.fully_covered and self.claims and all(c.status == SUPPORTED for c in self.claims):
            return "verified"
        return "defer"

    @property
    def block_reason(self) -> str | None:
        """``blocked_by`` text: reason codes only, never answer content."""
        if self.decision == "contradicted":
            codes = sorted({c.reason_code for c in self.with_status(CONTRADICTED)})
            return f"catalog_contradiction: {','.join(codes)}"
        if self.decision == "commitment":
            return "unverified_commitment: not stated in the product catalog"
        return None

    def corrections(self, limit: int = 4) -> str:
        """Catalog facts for the claims that failed, or ""."""
        facts = dict.fromkeys(c.evidence for c in self.with_status(CONTRADICTED) if c.evidence)
        if not facts:
            return ""
        return "\n\nFrom the catalog:\n" + "\n".join(f"- {fact}" for fact in list(facts)[:limit])
