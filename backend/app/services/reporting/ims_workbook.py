"""Excel export of the IMS action list: one sheet per action plus carry-forward."""

from datetime import datetime, timezone
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.schemas.ims import ImsActionList
from app.services.reporting.safe_excel import safe_text_cell

_HEADER_FILL = PatternFill(start_color="1E2A3A", end_color="1E2A3A", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_TITLE_FONT = Font(bold=True, size=13, color="1E2A3A")
_NOTE_FONT = Font(italic=True, size=9, color="666666")
_AMT = "#,##0.00"

NOTES = (
    "Decision support only: nothing has been sent to the GST portal. Take the actions in IMS yourself.",
    "Records left without any action in IMS are treated as deemed accepted when GSTR-2B is generated.",
    "Accepting a record in IMS does not by itself make the ITC eligible; sections 16 and 17 still apply.",
    "Pending may not be available for credit notes in some situations; check the portal.",
    "Check current GSTN advisories for IMS timelines before acting.",
)

SHEETS = (
    ("reject", "Reject"),
    ("pending", "Keep pending"),
    ("accept", "Accept"),
    ("not_in_ims", "Not in IMS (RCM)"),
)

ITEM_COLUMNS = [
    ("Supplier GSTIN", 18), ("Supplier name", 26), ("Document no.", 20), ("Date", 12), ("Doc type", 13),
    ("Taxable (₹)", 15), ("Tax (₹)", 13), ("Basis", 14), ("Reason", 60), ("Warnings", 50),
]


def _c(ws, value: Any, *, font=None, fill=None, fmt=None) -> WriteOnlyCell:
    return safe_text_cell(ws, value, font=font, fill=fill, number_format=fmt)


def _widths(ws, widths: list[int]) -> None:
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


SOURCE_LABEL = {
    "override": "Reviewer choice",
    "reviewer": "Reconciliation review",
    "engine": "Matching result",
    "carry_forward": "Earlier month",
    "reverse_charge": "Reverse charge",
}


def build_ims_workbook(data: ImsActionList) -> bytes:
    wb = Workbook(write_only=True)
    summary = wb.create_sheet("Summary")
    _widths(summary, [40, 14])
    client = (data.client_name or "") + (f" (GSTIN {data.client_gstin})" if data.client_gstin else "")
    summary.append([_c(summary, "IMS action list", font=_TITLE_FONT)])
    summary.append([_c(summary, f"Recipient: {client}   |   Period: {data.period_label}")])
    summary.append([_c(summary, f"Generated {datetime.now(timezone.utc):%d/%m/%Y %H:%M} UTC", font=_NOTE_FONT)])
    summary.append([])
    summary.append([_c(summary, "Action", font=_HEADER_FONT, fill=_HEADER_FILL), _c(summary, "Records", font=_HEADER_FONT, fill=_HEADER_FILL)])
    for key, title in SHEETS:
        summary.append([_c(summary, title), _c(summary, getattr(data.summary, key))])
    summary.append([_c(summary, "Open items from earlier months"), _c(summary, len(data.carry_forward))])
    summary.append([])
    for note in NOTES:
        summary.append([_c(summary, note, font=_NOTE_FONT)])

    for key, title in SHEETS:
        ws = wb.create_sheet(title)
        _widths(ws, [w for _, w in ITEM_COLUMNS])
        ws.append([_c(ws, name, font=_HEADER_FONT, fill=_HEADER_FILL) for name, _ in ITEM_COLUMNS])
        for i in (i for i in data.items if i.action == key):
            ws.append([
                _c(ws, i.supplier_gstin), _c(ws, i.supplier_name or ""), _c(ws, i.invoice_number),
                _c(ws, i.invoice_date.strftime("%d/%m/%Y") if i.invoice_date else ""), _c(ws, i.document_type or ""),
                _c(ws, float(i.taxable_value), fmt=_AMT), _c(ws, float(i.total_tax), fmt=_AMT),
                _c(ws, SOURCE_LABEL.get(i.source, i.source)), _c(ws, i.reason), _c(ws, "; ".join(i.warnings)),
            ])

    cf = wb.create_sheet("Carried forward")
    cf_cols = [("From month", 12), ("Supplier GSTIN", 18), ("Supplier name", 26), ("Invoice no.", 18), ("Date", 12),
               ("Taxable (₹)", 15), ("Tax (₹)", 13), ("Status", 22), ("Months outstanding", 12),
               ("ITC deadline (s.16(4))", 16), ("Days left", 10)]
    _widths(cf, [w for _, w in cf_cols])
    cf.append([_c(cf, n, font=_HEADER_FONT, fill=_HEADER_FILL) for n, _ in cf_cols])
    for c in data.carry_forward:
        cf.append([
            _c(cf, c.origin_period), _c(cf, c.supplier_gstin), _c(cf, c.supplier_name or ""), _c(cf, c.invoice_number),
            _c(cf, c.invoice_date.strftime("%d/%m/%Y") if c.invoice_date else ""),
            _c(cf, float(c.taxable_value), fmt=_AMT), _c(cf, float(c.total_tax), fmt=_AMT),
            _c(cf, "Found in this month's GSTR-2B" if c.status == "found_this_month" else "Still not in GSTR-2B"),
            _c(cf, c.months_outstanding), _c(cf, c.itc_deadline.strftime("%d/%m/%Y")), _c(cf, c.days_to_deadline),
        ])
    cf.append([])
    cf.append([_c(cf, "Deadline: 30 November after the end of the invoice's financial year, or the annual return "
                      "date if earlier (section 16(4) CGST Act). Verify against current law.", font=_NOTE_FONT)])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
