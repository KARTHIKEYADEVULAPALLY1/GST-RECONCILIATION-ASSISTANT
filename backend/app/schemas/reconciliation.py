"""Pydantic v2 schemas for reconciliation sessions, records, matching, and review."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class SessionCreate(BaseModel):
    """Payload to initiate a new reconciliation session."""

    period_month: int = Field(ge=1, le=12, description="Tax period month (1-12)")
    period_year: int = Field(ge=2017, le=2099, description="Tax period year (GST started July 2017)")
    name: str = Field(max_length=255, description="Human readable session name")


class SessionResponse(BaseModel):
    """Reconciliation session metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    period_month: int
    period_year: int
    name: str
    status: str
    pr_filename: str | None
    gstr2b_filename: str | None
    pr_record_count: int | None
    gstr2b_record_count: int | None
    created_at: datetime
    created_by: UUID


class PaginatedSessions(BaseModel):
    """Paginated list of reconciliation sessions."""

    items: list[SessionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class PRRecordSummary(BaseModel):
    """Summary of purchase register entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_gstin: str
    supplier_name: str | None
    invoice_number: str
    invoice_date: date | None
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    total_tax: Decimal


class GSTR2BRecordSummary(BaseModel):
    """Summary of government GSTR-2B portal entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_gstin: str
    supplier_name: str | None
    invoice_number: str
    invoice_date: date | None
    document_type: str | None
    reverse_charge: bool
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    total_tax: Decimal


class MatchResultResponse(BaseModel):
    """Matched comparison row with PR and GSTR-2B records."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    match_status: str
    taxable_diff: Decimal | None
    tax_diff: Decimal | None
    mismatch_reason: str | None
    reviewer_note: str | None
    reviewed_at: datetime | None
    pr_record: PRRecordSummary | None
    gstr2b_record: GSTR2BRecordSummary | None


class ReviewActionRequest(BaseModel):
    """Payload to accept or reject an individual match result."""

    reviewer_note: str | None = Field(default=None, max_length=1000)


class ManualLinkRequest(BaseModel):
    """Payload to manually link a PR record with a GSTR-2B record."""

    pr_record_id: UUID
    gstr2b_record_id: UUID
    reviewer_note: str | None = Field(default=None, max_length=1000)


class SessionSummary(BaseModel):
    """Statistical summary of reconciliation session outcomes."""

    total_pr: int
    total_gstr2b: int
    matched: int
    amount_mismatch: int
    pr_only: int
    gstr2b_only: int
    duplicates: int
    reviewed: int
    reconciliation_rate: float  # Percentage: matched / total_pr * 100
    total_records: int = 0


class PaginatedMatchResults(BaseModel):
    """Paginated list of match results."""

    items: list[MatchResultResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ValidationPreviewResponse(BaseModel):
    """File validation preview reporting parse warnings and errors."""

    pr_errors: list[dict[str, Any]]
    pr_warnings: list[dict[str, Any]]
    gstr2b_errors: list[dict[str, Any]]
    gstr2b_warnings: list[dict[str, Any]]
    pr_valid_count: int
    gstr2b_valid_count: int
