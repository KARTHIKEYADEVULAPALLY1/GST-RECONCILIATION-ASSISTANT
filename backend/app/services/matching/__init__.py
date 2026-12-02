"""Matching engine package: deterministic Level-1 matching, decimal arithmetic, and document classification."""

from app.services.matching.decimal_utils import (
    QUANTIZE_2DP,
    quantize,
    amounts_equal,
    amounts_within_tolerance,
    compute_diff,
)
from app.services.matching.engine import (
    MatchInput,
    MatchOutput,
    ReconciliationEngine,
)
from app.services.matching.classifier import (
    classify_document_type,
    add_mismatch_context,
)

__all__ = [
    "QUANTIZE_2DP",
    "quantize",
    "amounts_equal",
    "amounts_within_tolerance",
    "compute_diff",
    "MatchInput",
    "MatchOutput",
    "ReconciliationEngine",
    "classify_document_type",
    "add_mismatch_context",
]
