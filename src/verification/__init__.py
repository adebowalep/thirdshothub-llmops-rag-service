"""Deterministic checks of generated claims against the product catalog."""

from src.verification.claims import Claim, Report
from src.verification.guard import check_catalog_claims
from src.verification.verifier import verify

__all__ = ["Claim", "Report", "check_catalog_claims", "verify"]
