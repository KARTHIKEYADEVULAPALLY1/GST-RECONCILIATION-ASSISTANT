"""Multi-tab Excel reconciliation report generator (openpyxl, streaming write-only mode).

Write-only mode keeps memory flat for sessions with tens of thousands of rows. Amounts are
written as numbers (Excel stores IEEE doubles; values originate from 2-dp Decimals, so the
displayed figures are exact) with a 2-decimal Indian-style number format.
"""

from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from typing import Any, Iterable, Optional

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
AMBER_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
RED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
GREY_FILL = PatternFill(start_color="E7E6E6", end_color="E7E6E6", fill_type="solid")
HEADER_FILL = PatternFill(start_color="1E2A3A", end_color="1E2A3A", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
TITLE_FONT = Font(color="1E2A3A", bold=True, size=14)
SUBTITLE_FONT = Font(color="555555", italic=True, size=10)
BOLD_FONT = Font(bold=True)
DISCLAIMER_FONT = Font(color="777777", italic=True, size=9)
THIN_BORDER = Border(*(Side(style="thin", color="D3D3D3"),) * 4)
CURRENCY_FORMAT = "#,##0.00"

DISCLAIMER = (
    "DISCLAIMER: This report is generated for reconciliation purposes only. "
    "It does not constitute legal advice or a determination of Input Tax Credit (ITC) "
    "eligibility under the CGST Act, 2017. Eligibility depends on conditions beyond data "
    "matching; please consult a Chartered Accountant."
)

CATEGORY_LABELS = {
    "matched": "Matched",
    "amount_mismatch": "Amount / Tax Mismatch",
    "pr_only": "In PR, not in GSTR-2B",
    "gstr2b_only": "In GSTR-2B, not in PR",
    "duplicates": "Duplicate",
}

REVIEW_LABELS = {
    "accepted_by_reviewer": "Accepted",
    "rejected_by_reviewer": "Rejected",
    "manually_linked": "Manually linked",
}

# (header, width, kind) where kind in {"text", "amount"}
DETAIL_COLUMNS: list[tuple[str, int, str]] = [
    ("Category", 22, "text"),
    ("Engine Status", 22, "text"),
    ("Review Status", 16, "text"),
    ("Reason / Notes", 45, "text"),
    ("Supplier GSTIN", 18, "text"),
    ("Supplier Name", 28, "text"),
    ("PR Doc No", 18, "text"),
    ("PR Date", 12, "text"),
    ("PR Taxable (₹)", 16, "amount"),
    ("PR IGST (₹)", 13, "amount"),
    ("PR CGST (₹)", 13, "amount"),
    ("PR SGST (₹)", 13, "amount"),
    ("PR Cess (₹)", 12, "amount"),
    ("PR Total Tax (₹)", 15, "amount"),
    ("2B Doc No", 18, "text"),
    ("2B Doc Type", 14, "text"),
    ("2B Date", 12, "text"),
    ("2B Taxable (₹)", 16, "amount"),
    ("2B IGST (₹)", 13, "amount"),
    ("2B CGST (₹)", 13, "amount"),
    ("2B SGST (₹)", 13, "amount"),
    ("2B Cess (₹)", 12, "amount"),
    ("2B Total Tax (₹)", 15, "amount"),
    ("Taxable Diff (₹)", 15, "amount"),
    ("Tax Diff (₹)", 14, "amount"),
    ("Reviewer Note", 30, "text"),
    ("Reviewed At (UTC)", 19, "text"),
]

CATEGORY_FILL = {
    "matched": GREEN_FILL,
    "amount_mismatch": AMBER_FILL,
    "pr_only": RED_FILL,
    "gstr2b_only": RED_FILL,
    "duplicates": GREY_FILL,
}

# section id -> (sheet title, filter)
SECTION_SHEETS: dict[str, tuple[str, Any]] = {
    "matched": ("Matched", lambda r: r["category"] == "matched"),
    "mismatches": ("Amount Mismatches", lambda r: r["category"] == "amount_mismatch"),
    "pr_only": ("PR Only (Not in 2B)", lambda r: r["category"] == "pr_only"),
    "gstr2b_only": ("2B Only (Not in PR)", lambda r: r["category"] == "gstr2b_only"),
    "duplicates": ("Duplicates", lambda r: r["category"] == "duplicates"),
    "audit_log": ("Reviewer Actions", lambda r: r.get("reviewed_at") is not None),
}


def _num(value: Optional[Decimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _cell(ws, value: Any, *, font=None, fill=None, number_format=None, align=None) -> WriteOnlyCell:
    cell = WriteOnlyCell(ws, value=value)
    cell.border = THIN_BORDER
    if font:
        cell.font = font
    if fill:
        cell.fill = fill
    if number_format:
        cell.number_format = number_format
    if align:
        cell.alignment = align
    return cell


def _fmt_date(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return str(value)


def _row_values(r: dict) -> list[Any]:
    pr = r.get("pr_record") or {}
    g = r.get("gstr2b_record") or {}
    reviewed_at = r.get("reviewed_at")
    return [
        CATEGORY_LABELS.get(r["category"], r["category"]),
        (r.get("original_status") or r["match_status"]).replace("_", " ").title(),
        REVIEW_LABELS.get(r["match_status"], "Pending" if r["category"] != "matched" else ""),
        r.get("mismatch_reason") or "",
        pr.get("supplier_gstin") or g.get("supplier_gstin") or "",
        pr.get("supplier_name") or g.get("supplier_name") or "",
        pr.get("invoice_number") or "",
        _fmt_date(pr.get("invoice_date")),
        _num(pr.get("taxable_value")),
        _num(pr.get("igst")),
        _num(pr.get("cgst")),
        _num(pr.get("sgst")),
        _num(pr.get("cess")),
        _num(pr.get("total_tax")),
        g.get("invoice_number") or "",
        g.get("document_type") or "",
        _fmt_date(g.get("invoice_date")),
        _num(g.get("taxable_value")),
        _num(g.get("igst")),
        _num(g.get("cgst")),
        _num(g.get("sgst")),
        _num(g.get("cess")),
        _num(g.get("total_tax")),
        _num(r.get("taxable_diff")),
        _num(r.get("tax_diff")),
        r.get("reviewer_note") or "",
        reviewed_at.strftime("%Y-%m-%d %H:%M") if hasattr(reviewed_at, "strftime") else "",
    ]


def _write_detail_sheet(wb: Workbook, title: str, rows: Iterable[dict]) -> None:
    ws = wb.create_sheet(title)
    for idx, (_, width, _) in enumerate(DETAIL_COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "E2"

    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.append([_cell(ws, name, font=HEADER_FONT, fill=HEADER_FILL, align=center) for name, _, _ in DETAIL_COLUMNS])

    count = 0
    for r in rows:
        values = _row_values(r)
        fill = CATEGORY_FILL.get(r["category"])
        cells = []
        for col_idx, ((_, _, kind), value) in enumerate(zip(DETAIL_COLUMNS, values, strict=True)):
            if kind == "amount":
                cells.append(_cell(ws, value, number_format=CURRENCY_FORMAT))
            elif col_idx == 0:
                cells.append(_cell(ws, value, font=BOLD_FONT, fill=fill))
            else:
                cells.append(_cell(ws, value))
        ws.append(cells)
        count += 1

    if count:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(DETAIL_COLUMNS))}{count + 1}"
    ws.append([])
    ws.append([WriteOnlyCell(ws, value=DISCLAIMER)])


def _write_summary_sheet(wb: Workbook, *, session_name: str, period: str, summary: dict, meta: dict) -> None:
    ws = wb.create_sheet("Summary")
    ws.column_dimensions["A"].width = 2
    ws.column_dimensions["B"].width = 44
    ws.column_dimensions["C"].width = 24

    def title(value, font):
        c = WriteOnlyCell(ws, value=value)
        c.font = font
        return [None, c]

    ws.append([])
    ws.append(title(session_name, TITLE_FONT))
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ws.append(title(f"Tax period: {period}  |  Generated: {generated}", SUBTITLE_FONT))
    if meta.get("client"):
        ws.append(title(f"Client: {meta['client']}", SUBTITLE_FONT))
    details = f"Status: {meta.get('status', '')}  |  Tolerance: ₹{meta.get('tolerance') or '0.00'}"
    if meta.get("generated_by"):
        details += f"  |  Prepared by: {meta['generated_by']}"
    ws.append(title(details, SUBTITLE_FONT))
    ws.append([])
    ws.append([None, _cell(ws, "Metric", font=HEADER_FONT, fill=HEADER_FILL), _cell(ws, "Value", font=HEADER_FONT, fill=HEADER_FILL)])

    right = Alignment(horizontal="right")
    metrics: list[tuple[str, Any, bool]] = [
        ("Purchase Register records", summary.get("total_pr", 0), False),
        ("GSTR-2B records", summary.get("total_gstr2b", 0), False),
        ("Matched (exact or within tolerance)", summary.get("matched", 0), False),
        ("Amount / tax mismatches", summary.get("amount_mismatch", 0), False),
        ("In PR, not in GSTR-2B", summary.get("pr_only", 0), False),
        ("In GSTR-2B, not in PR", summary.get("gstr2b_only", 0), False),
        ("Duplicate records", summary.get("duplicates", 0), False),
        ("Reviewed items", summary.get("reviewed", 0), False),
        ("Exceptions pending review", summary.get("pending_review", 0), False),
        ("Match rate (matched / PR records)", f"{summary.get('reconciliation_rate', 0.0)}%", False),
        ("Total tax as per PR (₹)", summary.get("pr_total_tax"), True),
        ("Total tax as per GSTR-2B (₹)", summary.get("gstr2b_total_tax"), True),
        ("Tax on PR-only documents (₹)", summary.get("pr_only_tax"), True),
        ("Tax on GSTR-2B-only documents (₹)", summary.get("gstr2b_only_tax"), True),
        ("Net tax difference on mismatches (₹)", summary.get("mismatch_tax_diff"), True),
    ]
    for label, value, is_amount in metrics:
        ws.append([
            None,
            _cell(ws, label, font=BOLD_FONT),
            _cell(ws, _num(Decimal(str(value))) if is_amount and value is not None else value,
                  number_format=CURRENCY_FORMAT if is_amount else None, align=right),
        ])
    ws.append([])
    ws.append(title(DISCLAIMER, DISCLAIMER_FONT))


def generate_reconciliation_report(
    session_name: str,
    summary: dict,
    match_results: list[dict],
    period: str,
    sections: Optional[Iterable[str]] = None,
    meta: Optional[dict] = None,
) -> bytes:
    """Build the reconciliation workbook and return its bytes.

    ``match_results`` items need: category, match_status, original_status, mismatch_reason,
    reviewer_note, reviewed_at, taxable_diff, tax_diff, pr_record, gstr2b_record.
    ``sections`` selects optional tabs (see SECTION_SHEETS); Summary and All Records are always present.
    """
    selected = set(sections) if sections else set(SECTION_SHEETS)
    wb = Workbook(write_only=True)
    _write_summary_sheet(wb, session_name=session_name, period=period, summary=summary, meta=meta or {})
    _write_detail_sheet(wb, "All Records", match_results)
    for section_id, (title, predicate) in SECTION_SHEETS.items():
        if section_id in selected:
            _write_detail_sheet(wb, title, (r for r in match_results if predicate(r)))

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
