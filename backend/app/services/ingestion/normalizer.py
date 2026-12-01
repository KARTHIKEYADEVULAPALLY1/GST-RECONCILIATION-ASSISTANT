"""Data normalizers and validators for GST identifiers, invoice numbers, dates, and amounts."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
from typing import Any, Optional

# Official GSTIN regular expression pattern:
# 2 state digits + 5 PAN uppercase letters + 4 PAN digits + 1 PAN uppercase letter +
# 1 entity numeric/alphabetic char + 1 default 'Z' + 1 checksum character
GSTIN_PATTERN = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$')

# 2 decimal places quantization constant
QUANTIZE_2DP = Decimal('0.01')


def normalize_invoice_number(raw: Any) -> str:
    """Strip special chars [-/\\ ], uppercase, strip leading/trailing whitespace, return normalized string.

    Raises:
        ValueError: If raw is empty or contains no valid alphanumeric characters.
    """
    if raw is None:
        raise ValueError("Invoice number cannot be empty")
    raw_str = str(raw).strip()
    if not raw_str:
        raise ValueError("Invoice number cannot be empty")

    cleaned = re.sub(r'[-/\\ ]', '', raw_str.upper())
    if not cleaned:
        raise ValueError("Invoice number cannot be empty after stripping punctuation")
    return cleaned


def validate_gstin(gstin: Any) -> bool:
    """Validate a GSTIN against the official 15-character format regex.

    Returns:
        True if valid GSTIN format, False otherwise.
    """
    if not gstin:
        return False
    return bool(GSTIN_PATTERN.match(str(gstin).strip().upper()))


def parse_date(raw: Any) -> Optional[date]:
    """Parse dates in DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, or Excel serial number format.

    Handles:
    - Excel numeric date serials (days since 1899-12-30 accounting for 1900 leap year bug).
    - Python date/datetime instances.
    - Common string date patterns.

    Returns:
        date object if parsed successfully, None otherwise.
    """
    if raw is None:
        return None

    # Handle Excel numeric date serials
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if math.isnan(raw) or math.isinf(raw):
            return None
        try:
            excel_epoch = date(1899, 12, 30)
            return excel_epoch + timedelta(days=int(raw))
        except (ValueError, OverflowError):
            return None

    if isinstance(raw, datetime):
        return raw.date()

    if isinstance(raw, date):
        return raw

    raw_str = str(raw).strip()
    if not raw_str:
        return None

    formats = (
        '%d/%m/%Y',
        '%d-%m-%Y',
        '%Y-%m-%d',
        '%d %b %Y',
        '%d-%b-%Y',
        '%Y/%m/%d',
        '%m/%d/%Y',
    )
    for fmt in formats:
        try:
            return datetime.strptime(raw_str, fmt).date()
        except ValueError:
            continue

    return None


def to_decimal(raw: Any, field_name: str = "value") -> Decimal:
    """Convert any numeric input to Decimal with 2dp precision. NEVER uses float arithmetic.

    Uses ROUND_HALF_UP rounding to two decimal places.

    Raises:
        ValueError: For NaN, Inf, None, or unconvertable values.
    """
    if raw is None:
        raise ValueError(f"{field_name}: value is None")

    if isinstance(raw, float):
        if math.isnan(raw):
            raise ValueError(f"{field_name}: NaN value not allowed")
        if math.isinf(raw):
            raise ValueError(f"{field_name}: Infinity not allowed")
        # Convert via string representation to avoid float precision artifacts
        raw_str = str(raw)
    elif isinstance(raw, Decimal):
        raw_str = str(raw)
    elif isinstance(raw, (int, str)):
        raw_str = str(raw).strip()
        if not raw_str:
            raise ValueError(f"{field_name}: empty string cannot be converted to Decimal")
    else:
        raw_str = str(raw)

    try:
        d = Decimal(raw_str)
        return d.quantize(QUANTIZE_2DP, rounding=ROUND_HALF_UP)
    except InvalidOperation as e:
        raise ValueError(f"{field_name}: cannot convert '{raw}' to Decimal — {e}")
