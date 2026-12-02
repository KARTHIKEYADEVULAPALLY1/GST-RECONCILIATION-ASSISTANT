"""IMS (Invoice Management System) action recommendations and month-to-month carry-forward.

This is decision support only: nothing is sent to the GST portal. Rules reflect GSTN
guidance as summarised in public advisories at the time of writing:

* records with **no action** in IMS are treated as *deemed accepted* when GSTR-2B is generated;
* accepting a record in IMS does **not** by itself make the ITC eligible (sections 16/17 still apply);
* the **Pending** option is restricted for credit notes in several situations, so credit notes
  that would otherwise be "pending" carry a warning;
* reverse-charge documents are generally **not shown in IMS** — flagged as "check the portal";
* ITC must be claimed by **30 November** following the end of the financial year (or the annual
  return date, if earlier) — section 16(4) — used for the carry-forward deadline.

Recommendation order for each GSTR-2B record: reviewer override → reverse charge → reviewer
decision on the match → engine verdict (with carry-forward from earlier months for records not
in this month's books).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from app.models.reconciliation import MatchStatus
from app.services.matching.classifier import classify_document_type

ACTIONS = ("accept", "reject", "pending")
DEADLINE_SOON_DAYS = 60
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def period_label(month: int, year: int) -> str:
    return f"{_MONTHS[month - 1]} {year}"


def record_key(gstin: str, number_normalized: str, document_type: Optional[str], taxable: Optional[Decimal]) -> tuple[str, str, str]:
    """Matching key shared with the engine: (supplier GSTIN, document class, normalised number)."""
    return (gstin, classify_document_type(number_normalized, document_type, taxable), number_normalized)


def itc_deadline(invoice_date: Optional[date], period_month: int, period_year: int) -> date:
    """Section 16(4): 30 November after the end of the financial year of the invoice
    (falls back to the session period when the invoice date is unknown)."""
    year, month = (invoice_date.year, invoice_date.month) if invoice_date else (period_year, period_month)
    fy_end_year = year + 1 if month >= 4 else year
    return date(fy_end_year, 11, 30)


@dataclass
class CarryMatch:
    """An open "in books, not in GSTR-2B" item from an earlier month of the same client."""

    origin_session_id: str
    origin_month: int
    origin_year: int
    invoice_number: str
    invoice_date: Optional[date]
    supplier_gstin: str
    supplier_name: Optional[str]
    taxable_value: Decimal
    total_tax: Decimal
    key: tuple[str, str, str]


@dataclass
class Recommendation:
    action: str  # accept | reject | pending | not_in_ims
    source: str  # override | reverse_charge | reviewer | engine | carry_forward
    reason: str
    recommended_action: str  # what it would be without an override
    warnings: list[str] = field(default_factory=list)


def _base_recommendation(match_status: MatchStatus, engine_status: MatchStatus, carry: Optional[CarryMatch]) -> tuple[str, str, str]:
    if match_status == MatchStatus.REJECTED_BY_REVIEWER:
        return "reject", "reviewer", "Rejected by the reviewer during reconciliation"
    if match_status == MatchStatus.ACCEPTED_BY_REVIEWER:
        return "accept", "reviewer", "Accepted by the reviewer during reconciliation"
    if match_status == MatchStatus.MANUALLY_LINKED:
        if engine_status == MatchStatus.MATCHED:
            return "accept", "reviewer", "Linked to the purchase register by the reviewer; amounts agree"
        return "pending", "reviewer", "Linked by the reviewer but amounts differ: wait for the supplier's correction, or decide after checking"
    if engine_status in (MatchStatus.MATCHED, MatchStatus.MATCHED_WITH_TOLERANCE):
        return "accept", "engine", "Matches the purchase register"
    if engine_status in (MatchStatus.AMOUNT_MISMATCH, MatchStatus.INVOICE_NO_MISMATCH):
        return "pending", "engine", "Values differ from the purchase register: wait for the supplier's correction, or decide after checking"
    if engine_status == MatchStatus.GSTR2B_ONLY:
        if carry is not None:
            return (
                "accept",
                "carry_forward",
                f"Recorded in the books in {period_label(carry.origin_month, carry.origin_year)} "
                f"({carry.invoice_number}); now reported by the supplier",
            )
        return "pending", "engine", "Not found in the purchase register: check whether the goods/services were received and recorded"
    if engine_status == MatchStatus.DUPLICATE_IN_GSTR2B:
        return "pending", "engine", "Appears more than once in GSTR-2B: verify with the supplier"
    return "pending", "engine", "Review needed"


def recommend(
    *,
    match_status: MatchStatus,
    engine_status: MatchStatus,
    reverse_charge: bool,
    is_credit_note: bool,
    itc_availability: Optional[str],
    override_action: Optional[str],
    override_note: Optional[str],
    carry: Optional[CarryMatch] = None,
) -> Recommendation:
    """IMS action for one GSTR-2B record (see module docstring for the rule order)."""
    action, source, reason = _base_recommendation(match_status, engine_status, carry)
    if reverse_charge:
        action, source, reason = (
            "not_in_ims",
            "reverse_charge",
            "Reverse-charge document: generally not shown in IMS — check the portal",
        )
    recommended = action

    warnings: list[str] = []
    if override_action in ACTIONS:
        action, source = override_action, "override"
        reason = override_note or "Set by the reviewer"
    if is_credit_note and action == "pending":
        warnings.append("Pending may not be available for credit notes on the portal; you may need to accept or reject")
    if (itc_availability or "").strip().lower() in {"no", "n"}:
        warnings.append("GSTR-2B marks ITC as not available for this document")
    if action == "accept":
        warnings.append("Accepting in IMS does not by itself make the ITC eligible")
    return Recommendation(action=action, source=source, reason=reason, recommended_action=recommended, warnings=warnings)


def is_credit_note(number_normalized: str, document_type: Optional[str], taxable: Optional[Decimal]) -> bool:
    return classify_document_type(number_normalized, document_type, taxable) == "credit_note"


@dataclass
class CarryForwardStatus:
    item: CarryMatch
    status: str  # found_this_month | still_missing
    months_outstanding: int
    deadline: date
    days_to_deadline: int
    deadline_status: str  # ok | due_soon | passed
    found_record_id: Optional[str] = None


def carry_forward_status(
    items: list[CarryMatch],
    current_keys: dict[tuple[str, str, str], str],
    *,
    current_month: int,
    current_year: int,
    today: date,
) -> list[CarryForwardStatus]:
    """Status of earlier months' open items against this month's GSTR-2B (key -> record id)."""
    out: list[CarryForwardStatus] = []
    for item in items:
        months = (current_year * 12 + current_month) - (item.origin_year * 12 + item.origin_month)
        deadline = itc_deadline(item.invoice_date, item.origin_month, item.origin_year)
        days = (deadline - today).days
        deadline_status = "passed" if days < 0 else ("due_soon" if days <= DEADLINE_SOON_DAYS else "ok")
        found = current_keys.get(item.key)
        out.append(CarryForwardStatus(
            item=item,
            status="found_this_month" if found else "still_missing",
            months_outstanding=months,
            deadline=deadline,
            days_to_deadline=days,
            deadline_status=deadline_status,
            found_record_id=found,
        ))
    out.sort(key=lambda s: (s.status != "found_this_month", s.days_to_deadline, s.item.supplier_gstin))
    return out


def summarise(actions: list[str]) -> dict[str, Any]:
    return {a: actions.count(a) for a in ("accept", "reject", "pending", "not_in_ims")}
