"""Document classification and contextual reason enrichment for reconciliation results."""

from decimal import Decimal
from typing import Any, Literal, Optional

DocumentClass = Literal["invoice", "credit_note", "debit_note"]

CREDIT_NOTE_PREFIXES = ("CRN", "CN", "CREDIT")
DEBIT_NOTE_PREFIXES = ("DBN", "DN", "DEBIT")
_CREDIT_CODES = {"C", "CR", "CRN", "CDN-C"}
_DEBIT_CODES = {"D", "DR", "DBN", "CDN-D"}


def classify_document_type(
    invoice_number_normalized: str,
    document_type: Optional[str],
    taxable_value: Optional[Decimal] = None,
) -> DocumentClass:
    """Classify a document as an invoice, credit note or debit note.

    Precedence: explicit document/note/voucher type column, then a negative taxable value
    (books commonly record credit notes as negatives), then the document number prefix.
    The same function is applied to both PR and GSTR-2B so that identical inputs always
    produce identical classes.
    """
    if document_type:
        dt = str(document_type).strip().upper()
        if "CREDIT" in dt or dt in _CREDIT_CODES:
            return "credit_note"
        if "DEBIT" in dt or dt in _DEBIT_CODES:
            return "debit_note"
        if "INVOICE" in dt or dt in {"R", "REGULAR", "INV", "B2B", "PURCHASE"}:
            return "invoice"

    if taxable_value is not None and taxable_value < 0:
        return "credit_note"

    inv = (invoice_number_normalized or "").upper()
    if inv.startswith(CREDIT_NOTE_PREFIXES):
        return "credit_note"
    if inv.startswith(DEBIT_NOTE_PREFIXES):
        return "debit_note"
    return "invoice"


def add_mismatch_context(mismatch_reason: Optional[str], gstr2b_record: Optional[Any]) -> Optional[str]:
    """Append contextual flags (Reverse Charge, Credit/Debit Note, ITC not available)."""
    if gstr2b_record is None:
        return mismatch_reason

    flags: list[str] = []
    if getattr(gstr2b_record, "reverse_charge", False):
        flags.append("[Reverse Charge]")

    doc_class = classify_document_type(
        getattr(gstr2b_record, "invoice_number_normalized", "") or "",
        getattr(gstr2b_record, "document_type", None),
        getattr(gstr2b_record, "taxable_value", None),
    )
    if doc_class == "credit_note":
        flags.append("[Credit Note]")
    elif doc_class == "debit_note":
        flags.append("[Debit Note]")

    itc = (getattr(gstr2b_record, "itc_availability", None) or "").strip().lower()
    if itc in {"no", "n"}:
        flags.append("[ITC not available per GSTR-2B]")

    if not flags:
        return mismatch_reason
    suffix = " ".join(flags)
    return f"{mismatch_reason} {suffix}" if mismatch_reason else suffix
