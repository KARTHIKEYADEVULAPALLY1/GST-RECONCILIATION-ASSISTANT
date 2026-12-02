"""Ingestion package: normalization, parsing, and validation."""

from app.services.ingestion.normalizer import (
    GSTIN_PATTERN,
    gstin_checksum_valid,
    normalize_invoice_number,
    parse_date,
    to_decimal,
    to_optional_decimal,
    validate_gstin,
)
from app.services.ingestion.parser import (
    EmptyFileError,
    FileTooLargeError,
    MissingColumnsError,
    ParseError,
    ParseResult,
    UnsupportedFileFormatError,
    parse_gstr2b_file,
    parse_pr_file,
)
from app.services.ingestion.validator import (
    ValidationWarning,
    validate_gstr2b_records,
    validate_pr_records,
)

__all__ = [
    "GSTIN_PATTERN",
    "normalize_invoice_number",
    "validate_gstin",
    "gstin_checksum_valid",
    "parse_date",
    "to_decimal",
    "to_optional_decimal",
    "ParseError",
    "ParseResult",
    "FileTooLargeError",
    "UnsupportedFileFormatError",
    "EmptyFileError",
    "MissingColumnsError",
    "parse_pr_file",
    "parse_gstr2b_file",
    "ValidationWarning",
    "validate_pr_records",
    "validate_gstr2b_records",
]
