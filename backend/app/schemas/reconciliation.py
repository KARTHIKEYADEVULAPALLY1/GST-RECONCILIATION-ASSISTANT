"""Pydantic v2 schemas for reconciliation sessions, records, matching, and review."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SessionCreate(BaseModel):
    """Payload to initiate a new reconciliation session for one client and month."""

    client_id: UUID = Field(description="Client (of this firm) the reconciliation is for")
    period_month: int = Field(ge=1, le=12, description="Tax period month (1-12)")
    period_year: int = Field(ge=2017, le=2099, description="Tax period year (GST started July 2017)")
    name: str = Field(min_length=1, max_length=255, description="Human readable session name")

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Session name must not be blank")
        return value


class SessionResponse(BaseModel):
    """Reconciliation session metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_id: UUID
    client_name: str | None = None
    client_gstin: str | None = None
    period_month: int
    period_year: int
    name: str
    status: str
    pr_filename: str | None
    gstr2b_filename: str | None
    pr_record_count: int | None
    gstr2b_record_count: int | None
    match_tolerance: Decimal | None = None
    completed_at: datetime | None = None
    created_at: datetime
    created_by: UUID
    legal_hold: bool = False
    legal_hold_reason: str | None = None


class ImportRowError(BaseModel):
    """A spreadsheet row that could not be imported, with the reason."""

    row_number: int
    field: str
    raw_value: Any = None
    message: str
    sheet: str | None = None


class UploadResponse(SessionResponse):
    """Session after an upload, plus what happened to every row of the file."""

    total_rows: int
    imported_count: int
    rejected_row_count: int
    skipped_rows: int = 0
    errors: list[ImportRowError]
    errors_truncated: bool = False
    sheets_used: list[str] = []
    notices: list[str] = []


class SessionDashboardStats(BaseModel):
    """Tenant-wide (or client-filtered) aggregate session counts computed via SQL GROUP BY."""

    total: int = 0
    draft: int = 0
    files_uploaded: int = 0
    matching_in_progress: int = 0
    review_pending: int = 0
    completed: int = 0
    ready_to_match: int = 0


class PaginatedSessions(BaseModel):
    """Paginated list of reconciliation sessions."""

    items: list[SessionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    stats: SessionDashboardStats | None = None


class PRRecordSummary(BaseModel):
    """Summary of purchase register entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_gstin: str
    supplier_name: str | None
    invoice_number: str
    invoice_date: date | None
    document_type: str | None = None
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal = Decimal("0.00")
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
    place_of_supply: str | None = None
    itc_availability: str | None = None
    taxable_value: Decimal
    igst: Decimal
    cgst: Decimal
    sgst: Decimal
    cess: Decimal = Decimal("0.00")
    total_tax: Decimal


class MatchResultResponse(BaseModel):
    """Matched comparison row with PR and GSTR-2B records."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    match_status: str
    original_status: str | None = None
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
    """Statistical summary of reconciliation session outcomes.

    Category counts use the matching engine's verdict, so reviewer actions never move a
    record out of its category; ``reviewed`` / ``pending_review`` track review progress.
    """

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
    pending_review: int = 0  # exceptions (non-matched rows) not yet reviewed
    # Monetary view (sum of total tax incl. cess), for ITC exposure at a glance.
    pr_total_tax: Decimal = Decimal("0.00")
    gstr2b_total_tax: Decimal = Decimal("0.00")
    pr_only_tax: Decimal = Decimal("0.00")
    gstr2b_only_tax: Decimal = Decimal("0.00")
    mismatch_tax_diff: Decimal = Decimal("0.00")


class PaginatedMatchResults(BaseModel):
    """Paginated list of match results."""

    items: list[MatchResultResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ValidationIssue(BaseModel):
    """Cross-record validation finding on an imported row."""

    row_number: int
    field: str
    message: str
    severity: str


class ValidationPreviewResponse(BaseModel):
    """Import rejections (errors) and cross-record validation findings (warnings)."""

    pr_errors: list[ImportRowError]
    pr_warnings: list[ValidationIssue]
    gstr2b_errors: list[ImportRowError]
    gstr2b_warnings: list[ValidationIssue]
    pr_valid_count: int
    gstr2b_valid_count: int


class CompleteSessionRequest(BaseModel):
    """Sign-off payload. ``force`` (Admin only) completes despite unreviewed exceptions."""

    force: bool = False
    note: str | None = Field(default=None, max_length=1000)


class SuggestedMatch(BaseModel):
    """A proposed pairing of a PR-only and a GSTR-2B-only record (never applied automatically)."""

    pr_match_id: UUID
    gstr2b_match_id: UUID
    pr_record: PRRecordSummary
    gstr2b_record: GSTR2BRecordSummary
    score: int = Field(ge=0, le=100)
    confidence: str  # "high" | "medium"
    reasons: list[str]
    taxable_diff: Decimal
    tax_diff: Decimal


class SuggestedMatchList(BaseModel):
    items: list[SuggestedMatch]
    total: int
    high_confidence: int
