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

_GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Trailing time component on textual dates, e.g. "2024-04-15 00:00:00" (CSV export of an
# Excel date cell) or "2024-04-15T00:00:00".
_TIME_SUFFIX = re.compile(r'[ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?$')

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


def gstin_checksum_valid(gstin: Any) -> bool:
    """Verify the 15th (check) character of a format-valid GSTIN (GSTN mod-36 algorithm).

    Callers should treat a failure as a *warning* (likely typo), not a rejection:
    sample/legacy GSTINs that circulate in real files often fail the check digit.
    """
    value = str(gstin or "").strip().upper()
    if not GSTIN_PATTERN.match(value):
        return False
    total = 0
    for idx, char in enumerate(value[:14]):
        product = _GSTIN_CHARSET.index(char) * (2 if idx % 2 else 1)
        total += product // 36 + product % 36
    return _GSTIN_CHARSET[(36 - total % 36) % 36] == value[14]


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

    # Handle Excel numeric date serials (1900-01-01 to ~2199-12-31)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if math.isnan(raw) or math.isinf(raw):
            return None
        serial = int(raw)
        if serial < 1 or serial > 109572:
            return None
        try:
            excel_epoch = date(1899, 12, 30)
            return excel_epoch + timedelta(days=serial)
        except (ValueError, OverflowError):
            return None

    if isinstance(raw, datetime):
        return raw.date()

    if isinstance(raw, date):
        return raw

    raw_str = _TIME_SUFFIX.sub('', str(raw).strip())
    if not raw_str:
        return None

    # Day-first Indian formats are tried before the US fallback; four-digit years before two.
    formats = (
        '%d/%m/%Y',
        '%d-%m-%Y',
        '%d.%m.%Y',
        '%Y-%m-%d',
        '%d %b %Y',
        '%d-%b-%Y',
        '%Y/%m/%d',
        '%d/%m/%y',
        '%d-%m-%y',
        '%d.%m.%y',
        '%d-%b-%y',
        '%m/%d/%Y',
    )
    for fmt in formats:
        try:
            return datetime.strptime(raw_str, fmt).date()
        except ValueError:
            continue

    return None


# Currency markers and grouping characters stripped from textual amounts, e.g. "₹ 1,23,456.50".
_CURRENCY_TOKENS = re.compile(r'(?i)(\u20b9|rs\.?|inr)')
_NIL_AMOUNT_TOKENS = frozenset({'-', '--', 'nil', 'na', 'n/a'})


def _clean_amount_text(raw_str: str) -> str:
    """Normalise textual amounts: strip currency symbols, thousands separators and
    convert accounting negatives ``(1,234.00)`` / trailing minus ``1234.00-`` to ``-1234.00``."""
    text = _CURRENCY_TOKENS.sub('', raw_str)
    text = text.replace(',', '').replace('\u00a0', '').replace(' ', '').strip()
    negative = False
    if text.startswith('(') and text.endswith(')'):
        negative, text = True, text[1:-1]
    elif text.endswith('-') and len(text) > 1:
        negative, text = True, text[:-1]
    if negative and not text.startswith('-'):
        text = '-' + text
    return text


def to_decimal(raw: Any, field_name: str = "value") -> Decimal:
    """Convert any numeric input to Decimal with 2dp precision. NEVER uses float arithmetic.

    Accepts ints, Decimals, floats (via their shortest string repr) and text such as
    ``"1,234.50"``, ``"\u20b9 500"``, ``"Rs. 1,00,000"`` or ``"(250.00)"``.
    Uses ROUND_HALF_UP rounding to two decimal places.

    Raises:
        ValueError: For NaN, Inf, None, or unconvertable values.
    """
    if raw is None:
        raise ValueError(f"{field_name}: value is None")

    if isinstance(raw, bool):
        raise ValueError(f"{field_name}: boolean is not a valid amount")
    if isinstance(raw, float):
        if math.isnan(raw):
            raise ValueError(f"{field_name}: NaN value not allowed")
        if math.isinf(raw):
            raise ValueError(f"{field_name}: Infinity not allowed")
        # Convert via string representation to avoid float precision artifacts
        raw_str = repr(raw)
    elif isinstance(raw, Decimal):
        raw_str = str(raw)
    elif isinstance(raw, int):
        raw_str = str(raw)
    else:
        raw_str = str(raw).strip()
        if not raw_str:
            raise ValueError(f"{field_name}: empty string cannot be converted to Decimal")
        raw_str = _clean_amount_text(raw_str)

    try:
        d = Decimal(raw_str)
    except InvalidOperation as e:
        raise ValueError(f"{field_name}: cannot convert '{raw}' to Decimal") from e
    if not d.is_finite():
        raise ValueError(f"{field_name}: non-finite value '{raw}' not allowed")
    return d.quantize(QUANTIZE_2DP, rounding=ROUND_HALF_UP)


def to_optional_decimal(raw: Any, field_name: str = "value") -> Decimal:
    """Like :func:`to_decimal` but treats blank / nil markers ("", "-", "NA") as 0.00."""
    if raw is None:
        return Decimal("0.00")
    if isinstance(raw, str) and raw.strip().lower() in _NIL_AMOUNT_TOKENS | {''}:
        return Decimal("0.00")
    return to_decimal(raw, field_name)
