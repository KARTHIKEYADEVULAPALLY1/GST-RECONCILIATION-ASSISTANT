"""Professional multi-tab Excel reconciliation report generator using openpyxl."""

from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# Color constants
GREEN_FILL = PatternFill(start_color='C6EFCE', end_color='C6EFCE', fill_type='solid')
AMBER_FILL = PatternFill(start_color='FFEB9C', end_color='FFEB9C', fill_type='solid')
RED_FILL = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
HEADER_FILL = PatternFill(start_color='1E2A3A', end_color='1E2A3A', fill_type='solid')
HEADER_FONT = Font(color='FFFFFF', bold=True, size=11)
TITLE_FONT = Font(color='1E2A3A', bold=True, size=14)
SUBTITLE_FONT = Font(color='555555', italic=True, size=10)
BOLD_FONT = Font(bold=True)
DISCLAIMER_FONT = Font(color='777777', italic=True, size=9)

THIN_BORDER = Border(
    left=Side(style='thin', color='D3D3D3'),
    right=Side(style='thin', color='D3D3D3'),
    top=Side(style='thin', color='D3D3D3'),
    bottom=Side(style='thin', color='D3D3D3'),
)

CURRENCY_FORMAT = '#,##0.00'

DISCLAIMER = (
    "DISCLAIMER: This report is generated for reconciliation purposes only. "
    "It does not constitute legal advice or a determination of Input Tax Credit (ITC) "
    "eligibility under the CGST Act. Please consult a Chartered Accountant for "
    "statutory compliance and ITC determination."
)

DETAIL_COLUMNS = [
    ("Status", 18),
    ("Reason / Notes", 35),
    ("Supplier GSTIN", 18),
    ("Supplier Name", 25),
    ("PR Invoice No", 18),
    ("PR Date", 12),
    ("PR Taxable Value (\u20b9)", 18),
    ("PR Total Tax (\u20b9)", 16),
    ("GSTR-2B Invoice No", 20),
    ("GSTR-2B Date", 14),
    ("GSTR-2B Taxable Value (\u20b9)", 20),
    ("GSTR-2B Total Tax (\u20b9)", 18),
    ("Taxable Diff (\u20b9)", 16),
    ("Tax Diff (\u20b9)", 16),
    ("Reviewer Note", 25),
]


def _get_status_fill(status_val: str) -> PatternFill | None:
    """Return theme color fill for each match status."""
    norm = str(status_val).lower()
    if norm in ('matched', 'accepted_by_reviewer', 'matched_with_tolerance'):
        return GREEN_FILL
    elif norm in ('amount_mismatch', 'manually_linked'):
        return AMBER_FILL
    elif norm in ('pr_only', 'gstr2b_only', 'duplicate_in_pr', 'duplicate_in_gstr2b', 'rejected_by_reviewer'):
        return RED_FILL
    return None


def _format_cell(cell, value: Any, is_currency: bool = False):
    """Assign value, alignment, borders, and number format to a worksheet cell."""
    cell.border = THIN_BORDER
    if is_currency:
        cell.number_format = CURRENCY_FORMAT
        cell.alignment = Alignment(horizontal='right')
        if value is not None:
            cell.value = float(value) if isinstance(value, Decimal) else value
        else:
            cell.value = 0.00
    else:
        cell.value = value
        cell.alignment = Alignment(horizontal='left', vertical='center')


def _build_summary_sheet(ws, session_name: str, period: str, summary: dict):
    """Build high-level executive dashboard summary tab."""
    ws.views.sheetView[0].showGridLines = True

    # Title block
    ws['B2'] = session_name
    ws['B2'].font = TITLE_FONT
    ws['B3'] = f"Tax Period: {period} | Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}"
    ws['B3'].font = SUBTITLE_FONT

    # KPI Table
    headers = ["Metric", "Count / Value"]
    ws.cell(row=5, column=2, value=headers[0]).fill = HEADER_FILL
    ws.cell(row=5, column=2).font = HEADER_FONT
    ws.cell(row=5, column=3, value=headers[1]).fill = HEADER_FILL
    ws.cell(row=5, column=3).font = HEADER_FONT

    metrics = [
        ("Total Purchase Register Records", summary.get("total_pr", 0), False),
        ("Total GSTR-2B Records", summary.get("total_gstr2b", 0), False),
        ("Exact & Tolerant Matches", summary.get("matched", 0), False),
        ("Amount Mismatches", summary.get("amount_mismatch", 0), False),
        ("PR Only (Missing in 2B)", summary.get("pr_only", 0), False),
        ("GSTR-2B Only (Excess in 2B)", summary.get("gstr2b_only", 0), False),
        ("Duplicate Records", summary.get("duplicates", 0), False),
        ("Reviewed Items", summary.get("reviewed", 0), False),
        ("Reconciliation Rate", f"{summary.get('reconciliation_rate', 0.0)}%", False),
    ]

    for idx, (label, val, is_curr) in enumerate(metrics, start=6):
        c1 = ws.cell(row=idx, column=2, value=label)
        c2 = ws.cell(row=idx, column=3, value=val)
        c1.border = THIN_BORDER
        c2.border = THIN_BORDER
        c1.font = BOLD_FONT
        c2.alignment = Alignment(horizontal='right')

    ws.column_dimensions['B'].width = 38
    ws.column_dimensions['C'].width = 24

    # Disclaimer
    row_disc = len(metrics) + 8
    ws.cell(row=row_disc, column=2, value=DISCLAIMER).font = DISCLAIMER_FONT
    ws.merge_cells(start_row=row_disc, start_column=2, end_row=row_disc, end_column=5)


def _populate_rows(ws, results: list[dict]):
    """Write table headers and records with style formatting."""
    # Write Header row
    for col_idx, (col_name, col_width) in enumerate(DETAIL_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width

    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "A2"

    current_row = 2
    for r in results:
        status_val = r.get("match_status", "")
        pr = r.get("pr_record") or {}
        gstr = r.get("gstr2b_record") or {}

        supplier_gstin = pr.get("supplier_gstin") or gstr.get("supplier_gstin") or ""
        supplier_name = pr.get("supplier_name") or gstr.get("supplier_name") or ""

        row_data = [
            (status_val, False),
            (r.get("mismatch_reason") or "", False),
            (supplier_gstin, False),
            (supplier_name, False),
            (pr.get("invoice_number") or "", False),
            (str(pr.get("invoice_date") or ""), False),
            (pr.get("taxable_value"), True),
            (pr.get("total_tax"), True),
            (gstr.get("invoice_number") or "", False),
            (str(gstr.get("invoice_date") or ""), False),
            (gstr.get("taxable_value"), True),
            (gstr.get("total_tax"), True),
            (r.get("taxable_diff"), True),
            (r.get("tax_diff"), True),
            (r.get("reviewer_note") or "", False),
        ]

        status_fill = _get_status_fill(status_val)

        for col_idx, (val, is_curr) in enumerate(row_data, start=1):
            cell = ws.cell(row=current_row, column=col_idx)
            _format_cell(cell, val, is_curr)
            if col_idx == 1 and status_fill:
                cell.fill = status_fill
                cell.font = BOLD_FONT

        current_row += 1

    if current_row > 2:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(DETAIL_COLUMNS))}{current_row - 1}"

    # Disclaimer row
    disc_cell = ws.cell(row=current_row + 1, column=1, value=DISCLAIMER)
    disc_cell.font = DISCLAIMER_FONT


def _build_detail_sheet(ws, match_results: list[dict]):
    """Build comprehensive detail sheet containing all records."""
    ws.views.sheetView[0].showGridLines = True
    _populate_rows(ws, match_results)


def _build_filtered_sheet(ws, match_results: list[dict], allowed_statuses: list[str]):
    """Build dedicated filtered sheet for specific mismatch categories."""
    ws.views.sheetView[0].showGridLines = True
    filtered = [r for r in match_results if str(r.get("match_status", "")).lower() in allowed_statuses]
    _populate_rows(ws, filtered)


def generate_reconciliation_report(
    session_name: str,
    summary: dict,
    match_results: list[dict],
    period: str,
) -> bytes:
    """Generate professional Excel reconciliation workbook in memory.

    Returns:
        Raw bytes representing valid .xlsx spreadsheet file.
    """
    wb = Workbook()

    # Sheet 1: Summary
    ws_summary = wb.active
    ws_summary.title = "Summary"
    _build_summary_sheet(ws_summary, session_name, period, summary)

    # Sheet 2: Detail
    ws_detail = wb.create_sheet("Detail")
    _build_detail_sheet(ws_detail, match_results)

    # Sheet 3: PR Only
    ws_pr_only = wb.create_sheet("PR Only (Missing in GSTR-2B)")
    _build_filtered_sheet(ws_pr_only, match_results, ['pr_only'])

    # Sheet 4: GSTR-2B Only
    ws_gstr_only = wb.create_sheet("GSTR-2B Only (Excess)")
    _build_filtered_sheet(ws_gstr_only, match_results, ['gstr2b_only'])

    # Sheet 5: Mismatches
    ws_mismatches = wb.create_sheet("Amount Mismatches")
    _build_filtered_sheet(ws_mismatches, match_results, ['amount_mismatch'])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
