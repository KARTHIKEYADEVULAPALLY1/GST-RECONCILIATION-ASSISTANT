"""Supplier follow-up statements: what each supplier needs to look at, and how to ask them.

For one reconciliation session, open items are grouped by supplier GSTIN into three kinds:

* ``missing_in_2b``  – in the client's books but not in GSTR-2B (not reported by the supplier,
  or reported under another GSTIN / period);
* ``value_mismatch`` – reported with a different taxable value, tax, tax head or cess;
* ``not_in_books``   – reported by the supplier but not found in the client's books.

Items a reviewer has *accepted* are settled and left out; rejected and unreviewed items stay.
The wording is deliberately neutral: it asks the supplier to check, without legal conclusions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
import re
from typing import Any, Iterable, Optional

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.models.reconciliation import MatchStatus
from app.services.reporting.safe_excel import safe_text_cell

RUPEE = "₹"
ZERO = Decimal("0.00")

KIND_ORDER = ("missing_in_2b", "value_mismatch", "not_in_books")
KIND_TITLES = {
    "missing_in_2b": "In our books, not in GSTR-2B",
    "value_mismatch": "Reported with different values",
    "not_in_books": "Reported by you, not in our books",
}
KIND_ASKS = {
    "missing_in_2b": (
        "Please check whether these invoices are reported in your GSTR-1/IFF under our GSTIN "
        "{client_gstin} for the right period, and report or correct them if not."
    ),
    "value_mismatch": (
        "Please compare the values below with your return and correct them if your return is wrong, "
        "or tell us if our records need updating."
    ),
    "not_in_books": "Please send us a copy of these documents so we can check them against our records.",
}

_HEADER_FILL = PatternFill(start_color="1E2A3A", end_color="1E2A3A", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_TITLE_FONT = Font(bold=True, size=13, color="1E2A3A")
_SECTION_FONT = Font(bold=True, size=11, color="1E2A3A")
_NOTE_FONT = Font(italic=True, size=9, color="666666")
_AMOUNT_FMT = "#,##0.00"


@dataclass
class FollowUpItem:
    kind: str
    invoice_number: str
    invoice_date: Optional[date]
    document_type: Optional[str]
    our_taxable: Optional[Decimal]
    our_tax: Optional[Decimal]
    reported_taxable: Optional[Decimal]
    reported_tax: Optional[Decimal]
    reported_invoice_number: Optional[str]
    detail: Optional[str]
    review_status: str  # "pending" | "rejected" | "linked"

    @property
    def tax_at_stake(self) -> Decimal:
        """Tax the item puts at issue: our claim for missing items, the gap for mismatches."""
        if self.kind == "missing_in_2b":
            return abs(self.our_tax or ZERO)
        if self.kind == "value_mismatch":
            return abs(abs(self.our_tax or ZERO) - abs(self.reported_tax or ZERO))
        return abs(self.reported_tax or ZERO)


@dataclass
class SupplierFollowUp:
    supplier_gstin: str
    supplier_name: Optional[str]
    items: list[FollowUpItem] = field(default_factory=list)

    def count(self, kind: str) -> int:
        return sum(1 for i in self.items if i.kind == kind)

    def tax(self, kind: str) -> Decimal:
        return sum((i.tax_at_stake for i in self.items if i.kind == kind), ZERO)

    @property
    def total_tax_at_stake(self) -> Decimal:
        return sum((i.tax_at_stake for i in self.items), ZERO)


def _kind_for(engine_status: MatchStatus, has_pr: bool, has_2b: bool) -> Optional[str]:
    if engine_status == MatchStatus.PR_ONLY and has_pr and not has_2b:
        return "missing_in_2b"
    if engine_status == MatchStatus.GSTR2B_ONLY and has_2b and not has_pr:
        return "not_in_books"
    if engine_status in (MatchStatus.AMOUNT_MISMATCH, MatchStatus.INVOICE_NO_MISMATCH) and has_pr and has_2b:
        return "value_mismatch"
    return None


def build_followups(match_rows: Iterable[Any]) -> list[SupplierFollowUp]:
    """Group open items by supplier. ``match_rows`` are MatchResult rows with records loaded."""
    suppliers: dict[str, SupplierFollowUp] = {}
    for m in match_rows:
        if m.match_status == MatchStatus.ACCEPTED_BY_REVIEWER:
            continue
        engine_status = m.original_status or m.match_status
        pr, g = m.pr_record, m.gstr2b_record
        kind = _kind_for(engine_status, pr is not None, g is not None)
        if kind is None:
            continue
        base = pr or g
        review_status = {
            MatchStatus.REJECTED_BY_REVIEWER: "rejected",
            MatchStatus.MANUALLY_LINKED: "linked",
        }.get(m.match_status, "pending")
        item = FollowUpItem(
            kind=kind,
            invoice_number=base.invoice_number,
            invoice_date=base.invoice_date,
            document_type=(g.document_type if g is not None else None) or (pr.document_type if pr is not None else None),
            our_taxable=pr.taxable_value if pr is not None else None,
            our_tax=pr.total_tax if pr is not None else None,
            reported_taxable=g.taxable_value if g is not None else None,
            reported_tax=g.total_tax if g is not None else None,
            reported_invoice_number=(
                g.invoice_number if (g is not None and pr is not None and g.invoice_number != pr.invoice_number) else None
            ),
            detail=m.mismatch_reason if kind == "value_mismatch" else None,
            review_status=review_status,
        )
        entry = suppliers.setdefault(
            base.supplier_gstin, SupplierFollowUp(supplier_gstin=base.supplier_gstin, supplier_name=None)
        )
        if not entry.supplier_name:
            entry.supplier_name = (g.supplier_name if g is not None else None) or (pr.supplier_name if pr is not None else None)
        entry.items.append(item)

    for s in suppliers.values():
        s.items.sort(key=lambda i: (KIND_ORDER.index(i.kind), i.invoice_date or date.min, i.invoice_number))
    return sorted(suppliers.values(), key=lambda s: (-s.total_tax_at_stake, s.supplier_name or "", s.supplier_gstin))


# ─── Email text ─────────────────────────────────────────────────────────────────────────

def _fmt_date(d: Optional[date]) -> str:
    return d.strftime("%d/%m/%Y") if d else "date not given"


def _money(value: Optional[Decimal]) -> str:
    return f"{RUPEE}{abs(value or ZERO):,.2f}"


def email_text(s: SupplierFollowUp, *, client_name: str, client_gstin: Optional[str], period_label: str, firm_name: str) -> tuple[str, str]:
    """(subject, body) for a polite request to the supplier."""
    subject = f"GST reconciliation for {period_label}: {client_name}: invoices to check"
    gstin_text = client_gstin or "our GSTIN"
    lines = [
        f"Dear {s.supplier_name or 'Sir/Madam'},",
        "",
        f"While reconciling {client_name}'s purchase records for {period_label} with GSTR-2B, "
        f"we found the following documents from your GSTIN {s.supplier_gstin} that need your attention.",
    ]
    n = 0
    for kind in KIND_ORDER:
        items = [i for i in s.items if i.kind == kind]
        if not items:
            continue
        n += 1
        lines += ["", f"{n}. {KIND_TITLES[kind]}", KIND_ASKS[kind].format(client_gstin=gstin_text)]
        for i in items:
            if kind == "missing_in_2b":
                lines.append(f"   - {i.invoice_number} dated {_fmt_date(i.invoice_date)}: taxable {_money(i.our_taxable)}, tax {_money(i.our_tax)}")
            elif kind == "value_mismatch":
                number = f"{i.invoice_number}" + (f" (reported as {i.reported_invoice_number})" if i.reported_invoice_number else "")
                lines.append(
                    f"   - {number} dated {_fmt_date(i.invoice_date)}: our records taxable {_money(i.our_taxable)}, "
                    f"tax {_money(i.our_tax)}; your return taxable {_money(i.reported_taxable)}, tax {_money(i.reported_tax)}"
                )
            else:
                lines.append(f"   - {i.invoice_number} dated {_fmt_date(i.invoice_date)}: taxable {_money(i.reported_taxable)}, tax {_money(i.reported_tax)}")
    lines += [
        "",
        "Please let us know once this is done, or if you think our records need correcting.",
        "",
        "Regards,",
        firm_name,
        f"on behalf of {client_name}" + (f" (GSTIN {client_gstin})" if client_gstin else ""),
    ]
    return subject, "\n".join(lines)


# ─── Workbook ───────────────────────────────────────────────────────────────────────────

_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_title(s: SupplierFollowUp, used: set[str]) -> str:
    base = _SHEET_BAD.sub(" ", f"{(s.supplier_name or 'Supplier')[:14].strip()} {s.supplier_gstin[-5:]}").strip()[:31]
    title, n = base, 2
    while title.lower() in used:
        suffix = f" ({n})"
        title, n = base[: 31 - len(suffix)] + suffix, n + 1
    used.add(title.lower())
    return title


def _cell(ws, value: Any, *, font=None, fill=None, fmt=None, wrap=False) -> WriteOnlyCell:
    return safe_text_cell(
        ws,
        value,
        font=font,
        fill=fill,
        number_format=fmt,
        alignment=Alignment(wrap_text=True, vertical="top") if wrap else None,
    )


def _num(v: Optional[Decimal]) -> Optional[float]:
    return float(abs(v)) if v is not None else None


ITEM_COLUMNS = [
    ("Invoice / note no.", 22),
    ("Date", 12),
    ("Doc type", 13),
    ("Taxable as per our books (₹)", 18),
    ("Tax as per our books (₹)", 16),
    ("Taxable as per GSTR-2B (₹)", 18),
    ("Tax as per GSTR-2B (₹)", 16),
    ("Details", 55),
    ("Review status", 14),
]


def _write_supplier_sheet(wb: Workbook, s: SupplierFollowUp, title: str, meta: dict) -> None:
    ws = wb.create_sheet(title)
    for idx, (_, width) in enumerate(ITEM_COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.append([_cell(ws, f"Supplier follow-up: {s.supplier_name or s.supplier_gstin}", font=_TITLE_FONT)])
    ws.append([_cell(ws, f"Supplier GSTIN: {s.supplier_gstin}")])
    client = meta["client_name"] + (f" (GSTIN {meta['client_gstin']})" if meta.get("client_gstin") else "")
    ws.append([_cell(ws, f"Recipient: {client}   |   Period: {meta['period_label']}")])
    ws.append([_cell(ws, f"Prepared by {meta['firm_name']} on {datetime.now(timezone.utc):%d/%m/%Y}", font=_NOTE_FONT)])

    for kind in KIND_ORDER:
        items = [i for i in s.items if i.kind == kind]
        if not items:
            continue
        ws.append([])
        ws.append([_cell(ws, f"{KIND_TITLES[kind]} ({len(items)})", font=_SECTION_FONT)])
        ws.append([_cell(ws, KIND_ASKS[kind].format(client_gstin=meta.get("client_gstin") or "our GSTIN"), font=_NOTE_FONT)])
        ws.append([_cell(ws, name, font=_HEADER_FONT, fill=_HEADER_FILL) for name, _ in ITEM_COLUMNS])
        for i in items:
            number = i.invoice_number + (f" (2B: {i.reported_invoice_number})" if i.reported_invoice_number else "")
            ws.append([
                _cell(ws, number),
                _cell(ws, i.invoice_date.strftime("%d/%m/%Y") if i.invoice_date else ""),
                _cell(ws, i.document_type or ""),
                _cell(ws, _num(i.our_taxable), fmt=_AMOUNT_FMT),
                _cell(ws, _num(i.our_tax), fmt=_AMOUNT_FMT),
                _cell(ws, _num(i.reported_taxable), fmt=_AMOUNT_FMT),
                _cell(ws, _num(i.reported_tax), fmt=_AMOUNT_FMT),
                _cell(ws, i.detail or "", wrap=True),
                _cell(ws, i.review_status.title()),
            ])
    ws.append([])
    ws.append([_cell(ws, "Amounts are shown as absolute values. This statement supports reconciliation only.", font=_NOTE_FONT)])


def build_followup_workbook(suppliers: list[SupplierFollowUp], meta: dict) -> bytes:
    """Index sheet plus one sheet per supplier. ``meta``: client_name, client_gstin, period_label, firm_name."""
    wb = Workbook(write_only=True)
    index = wb.create_sheet("Index")
    widths = [34, 18, 14, 16, 16, 18, 26]
    for idx, w in enumerate(widths, start=1):
        index.column_dimensions[get_column_letter(idx)].width = w
    client = meta["client_name"] + (f" (GSTIN {meta['client_gstin']})" if meta.get("client_gstin") else "")
    index.append([_cell(index, "Supplier follow-up statements", font=_TITLE_FONT)])
    index.append([_cell(index, f"Recipient: {client}   |   Period: {meta['period_label']}")])
    index.append([])
    headers = ["Supplier", "GSTIN", "Not in GSTR-2B", "Value differences", "Not in our books", f"Tax at stake ({RUPEE})", "Sheet"]
    index.append([_cell(index, h, font=_HEADER_FONT, fill=_HEADER_FILL) for h in headers])

    used: set[str] = {"index"}
    titles = [_sheet_title(s, used) for s in suppliers]
    for s, title in zip(suppliers, titles, strict=True):
        index.append([
            _cell(index, s.supplier_name or ""),
            _cell(index, s.supplier_gstin),
            _cell(index, s.count("missing_in_2b")),
            _cell(index, s.count("value_mismatch")),
            _cell(index, s.count("not_in_books")),
            _cell(index, float(s.total_tax_at_stake), fmt=_AMOUNT_FMT),
            _cell(index, title),
        ])
    if not suppliers:
        index.append([_cell(index, "No open items: nothing to follow up with suppliers.", font=_NOTE_FONT)])

    for s, title in zip(suppliers, titles, strict=True):
        _write_supplier_sheet(wb, s, title, meta)

    out = BytesIO()
    wb.save(out)
    return out.getvalue()
