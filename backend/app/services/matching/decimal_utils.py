"""High-precision Decimal arithmetic utilities ensuring compliance with GST rounding rules."""

from decimal import Decimal, ROUND_HALF_UP

QUANTIZE_2DP = Decimal('0.01')


def quantize(value: Decimal) -> Decimal:
    """Quantize a Decimal value to 2 decimal places using standard ROUND_HALF_UP."""
    return value.quantize(QUANTIZE_2DP, rounding=ROUND_HALF_UP)


def amounts_equal(a: Decimal, b: Decimal) -> bool:
    """Return True if two amounts are equal after rounding to 2 decimal places."""
    return quantize(a) == quantize(b)


def amounts_within_tolerance(a: Decimal, b: Decimal, tolerance: Decimal) -> bool:
    """Check if the absolute difference between two quantized amounts is within tolerance."""
    return abs(quantize(a) - quantize(b)) <= quantize(tolerance)


def compute_diff(pr_value: Decimal, gstr_value: Decimal) -> Decimal:
    """Compute difference as PR - GSTR2B. Positive indicates excess in Purchase Register."""
    return quantize(pr_value - gstr_value)
