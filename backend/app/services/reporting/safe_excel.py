"""Safe Excel cell helpers preventing CSV/spreadsheet formula injection (CWE-1236)."""

from __future__ import annotations

from typing import Any

from openpyxl.cell import WriteOnlyCell

_FORMULA_PREFIXES = ("=", "+", "-", "@")
_DANGEROUS_LEADING = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_text(value: Any) -> Any:
    """Neutralize user-controlled strings that could execute as spreadsheet formulas.

    Numeric types (``int``, ``float``, ``Decimal``), booleans, ``None``, and ``date``/``datetime``
    values pass through untouched. Strings beginning with ``=``, ``+``, ``-``, ``@``, tab
    (``\\t``), or carriage return (``\\r``) — or ASCII whitespace followed by ``=+-@`` — are
    prefixed with a literal single quote ``'`` so spreadsheet applications display them as text.
    """
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip(" \t\r\n")
    if value[0] in _DANGEROUS_LEADING or (stripped and stripped[0] in _FORMULA_PREFIXES):
        return "'" + value
    return value


def safe_text_cell(
    ws: Any,
    value: Any,
    *,
    allow_formula: bool = False,
    font: Any = None,
    fill: Any = None,
    border: Any = None,
    number_format: str | None = None,
    alignment: Any = None,
) -> WriteOnlyCell:
    """Create a styled ``WriteOnlyCell`` with formula-injection protection enabled by default.

    Set ``allow_formula=True`` only for formulas explicitly constructed by trusted application code.
    """
    cell_value = value if allow_formula else sanitize_excel_text(value)
    cell = WriteOnlyCell(ws, value=cell_value)
    if border is not None:
        cell.border = border
    if font is not None:
        cell.font = font
    if fill is not None:
        cell.fill = fill
    if number_format is not None:
        cell.number_format = number_format
    if alignment is not None:
        cell.alignment = alignment
    return cell
