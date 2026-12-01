"""Unit tests for ingestion normalizers, GSTIN validation, and Decimal precision."""

from datetime import date
from decimal import Decimal
import pytest

from app.services.ingestion.normalizer import (
    normalize_invoice_number,
    parse_date,
    to_decimal,
    validate_gstin,
)


@pytest.mark.parametrize(
    "raw_input, expected",
    [
        ("INV-001/2024", "INV0012024"),
        ("inv 001", "INV001"),
        ("  INV/001  ", "INV001"),
        ("ABC\\123-45", "ABC12345"),
        ("00123/45", "0012345"),
    ],
)
def test_normalize_invoice_number_valid(raw_input, expected):
    """Verify invoice number cleaning and normalization."""
    assert normalize_invoice_number(raw_input) == expected


@pytest.mark.parametrize("empty_input", ["", "   ", None, "---///"])
def test_normalize_invoice_number_invalid(empty_input):
    """Verify that empty or non-informative invoice numbers raise ValueError."""
    with pytest.raises(ValueError):
        normalize_invoice_number(empty_input)


@pytest.mark.parametrize(
    "gstin, expected_valid",
    [
        ("27AAPFU0939F1ZV", True),
        ("29GGGGG1314R9Z6", True),
        ("27aapfu0939f1zv", True),
        ("INVALID", False),
        ("", False),
        (None, False),
        ("27AAPFU0939F1XZ", False),  # 14th char is X instead of Z
        ("27AAPFU0939F1Z", False),   # Only 14 chars
        ("27AAPFU0939F1ZVV", False), # 16 chars
    ],
)
def test_validate_gstin(gstin, expected_valid):
    """Test official 15-character GSTIN format regex validation."""
    assert validate_gstin(gstin) is expected_valid


@pytest.mark.parametrize(
    "raw_date, expected_date",
    [
        ("01/04/2024", date(2024, 4, 1)),
        ("01-04-2024", date(2024, 4, 1)),
        ("2024-04-01", date(2024, 4, 1)),
        (45383, date(2024, 4, 1)),  # Excel serial for 2024-04-01
        (date(2024, 4, 1), date(2024, 4, 1)),
        ("01 Apr 2024", date(2024, 4, 1)),
        ("invalid", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_date(raw_date, expected_date):
    """Test date parsing across string formats, date objects, and Excel serial numbers."""
    assert parse_date(raw_date) == expected_date


@pytest.mark.parametrize(
    "raw_val, expected_decimal",
    [
        ("1000.50", Decimal("1000.50")),
        (1000, Decimal("1000.00")),
        ("1000", Decimal("1000.00")),
        (1000.505, Decimal("1000.51")),  # ROUND_HALF_UP rounding
        ("1000.504", Decimal("1000.50")),
        (Decimal("250.75"), Decimal("250.75")),
        ("0.00", Decimal("0.00")),
    ],
)
def test_to_decimal_valid(raw_val, expected_decimal):
    """Test conversion to exact 2-decimal-place Decimal using ROUND_HALF_UP."""
    result = to_decimal(raw_val)
    assert result == expected_decimal
    assert isinstance(result, Decimal)


@pytest.mark.parametrize(
    "invalid_val",
    [
        float('nan'),
        float('inf'),
        float('-inf'),
        None,
        "abc",
        "",
        "   ",
    ],
)
def test_to_decimal_invalid(invalid_val):
    """Ensure invalid, NaN, infinity, or empty inputs raise ValueError."""
    with pytest.raises(ValueError):
        to_decimal(invalid_val)
