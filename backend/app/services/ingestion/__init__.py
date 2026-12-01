"""Ingestion package: normalization, parsing, and validation."""

from app.services.ingestion.normalizer import (
    GSTIN_PATTERN,
    normalize_invoice_number,
    validate_gstin,
    parse_date,
    to_decimal,
)
from app.services.ingestion.parser import (
    ParseError,
    ParseResult,
    FileTooLargeError,
    UnsupportedFileFormatError,
    EmptyFileError,
    parse_pr_file,
    parse_gstr2b_file,
)
from app.services.ingestion.validator import (
    ValidationWarning,
    validate_pr_records,
    validate_gstr2b_records,
)

__all__ = [
    "GSTIN_PATTERN",
    "normalize_invoice_number",
    "validate_gstin",
    "parse_date",
    "to_decimal",
    "ParseError",
    "ParseResult",
    "FileTooLargeError",
    "UnsupportedFileFormatError",
    "EmptyFileError",
    "parse_pr_file",
    "parse_gstr2b_file",
    "ValidationWarning",
    "validate_pr_records",
    "validate_gstr2b_records",
]
