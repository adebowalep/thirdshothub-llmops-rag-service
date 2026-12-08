"""The fact-checker as the request paths use it: switchable and never fatal."""

import logging

from src import metrics
from src.config import settings
from src.safe_log import log_failure
from src.verification.claims import Report
from src.verification.verifier import verify

LOGGER = logging.getLogger(__name__)


def check_catalog_claims(answer: str) -> Report | None:
    """None when switched off or broken, in which case the judge decides alone."""
    if not settings.fact_check:
        return None
    try:
        report = verify(answer)
    except Exception as exc:
        log_failure(LOGGER, logging.ERROR, "Catalog fact-check failed", exc)
        metrics.increment("fact_check_errors")
        return None
    metrics.increment(f"fact_check:{report.decision}")
    return report
