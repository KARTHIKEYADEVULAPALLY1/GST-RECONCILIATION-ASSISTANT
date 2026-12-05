"""Pydantic v2 schemas for Excel report generation and download."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from decimal import Decimal

from pydantic import BaseModel

ReportSection = Literal[
    "executive_summary",
    "matched",
    "mismatches",
    "pr_only",
    "gstr2b_only",
    "duplicates",
    "audit_log",
]
ALL_REPORT_SECTIONS: tuple[str, ...] = (
    "executive_summary",
    "matched",
    "mismatches",
    "pr_only",
    "gstr2b_only",
    "duplicates",
    "audit_log",
)


class ReportGenerateRequest(BaseModel):
    """Which workbook tabs to include.

    ``None`` (omitted) includes every optional section; ``[]`` includes only "Summary" and "All Records".
    """

    sections: list[ReportSection] | None = None


class ReportJobResponse(BaseModel):
    """Report availability metadata; ``download_url`` streams a freshly generated workbook."""

    job_id: UUID
    session_id: UUID
    status: str  # "ready"
    created_at: datetime
    download_url: str


class SupplierFollowUpItemOut(BaseModel):
    kind: Literal["missing_in_2b", "value_mismatch", "not_in_books"]
    invoice_number: str
    invoice_date: date | None
    document_type: str | None
    our_taxable: Decimal | None
    our_tax: Decimal | None
    reported_taxable: Decimal | None
    reported_tax: Decimal | None
    reported_invoice_number: str | None
    detail: str | None
    review_status: str


class SupplierFollowUpOut(BaseModel):
    supplier_gstin: str
    supplier_name: str | None
    missing_in_2b: int
    value_mismatch: int
    not_in_books: int
    tax_at_stake: Decimal
    email_subject: str
    email_body: str
    items: list[SupplierFollowUpItemOut]


class SupplierFollowUpList(BaseModel):
    client_name: str | None
    client_gstin: str | None
    period_label: str
    suppliers: list[SupplierFollowUpOut]
