"""Document classification and contextual reason enrichment for reconciliation results."""

from typing import Optional
from app.models.reconciliation import GSTR2BRecord

CREDIT_NOTE_PREFIXES = ('CN', 'CRN', 'CREDIT')
DEBIT_NOTE_PREFIXES = ('DN', 'DBN', 'DEBIT')


def classify_document_type(invoice_number_normalized: str, document_type: Optional[str]) -> str:
    """Determine document type from GSTR-2B document_type field or invoice number prefix.

    Returns:
        One of 'credit_note', 'debit_note', or 'invoice'.
    """
    if document_type:
        dt = document_type.upper()
        if 'CREDIT' in dt:
            return 'credit_note'
        if 'DEBIT' in dt:
            return 'debit_note'
        if 'INVOICE' in dt:
            return 'invoice'

    inv = (invoice_number_normalized or '').upper()
    if any(inv.startswith(p) for p in CREDIT_NOTE_PREFIXES):
        return 'credit_note'
    if any(inv.startswith(p) for p in DEBIT_NOTE_PREFIXES):
        return 'debit_note'

    return 'invoice'


def add_mismatch_context(
    mismatch_reason: Optional[str],
    gstr2b_record: Optional[GSTR2BRecord],
) -> Optional[str]:
    """Append contextual flags (e.g. Reverse Charge, Credit Note) to a mismatch reason."""
    if not gstr2b_record:
        return mismatch_reason

    flags: list[str] = []
    if gstr2b_record.reverse_charge:
        flags.append("[Reverse Charge]")

    doc_type = classify_document_type(
        gstr2b_record.invoice_number_normalized or '',
        gstr2b_record.document_type,
    )
    if doc_type == 'credit_note':
        flags.append("[Credit Note]")
    elif doc_type == 'debit_note':
        flags.append("[Debit Note]")

    if not flags:
        return mismatch_reason

    suffix = " ".join(flags)
    return f"{mismatch_reason} {suffix}" if mismatch_reason else suffix
