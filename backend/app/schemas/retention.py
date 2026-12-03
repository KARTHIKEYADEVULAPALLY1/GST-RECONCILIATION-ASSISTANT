"""Schemas for data retention, legal hold and deletion."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.services.retention import MAX_RETENTION_MONTHS, MIN_RETENTION_MONTHS
from app.services.user_retention import MAX_USER_RETENTION_MONTHS, MIN_USER_RETENTION_MONTHS


def _required_text(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 3:
        raise ValueError("Please give a reason (at least 3 characters)")
    return value


class RetentionSessionItem(BaseModel):
    session_id: UUID
    session_name: str
    client_id: UUID
    client_name: str
    client_gstin: str | None
    period_month: int
    period_year: int
    status: str
    retention_months: int
    financial_year: str
    annual_return_due_date: date
    due_date_extended: bool
    normal_expiry_date: date
    hold_disposal_date: date | None
    disposal_expiry_date: date | None
    expiry_date: date
    expiry_basis: str
    expired: bool
    deletable: bool
    pr_records: int
    gstr2b_records: int
    match_results: int
    legal_hold: bool
    legal_hold_reason: str | None
    legal_hold_at: datetime | None


class RetentionClient(BaseModel):
    id: UUID
    name: str
    gstin: str | None
    is_active: bool
    retention_months: int


class DueDateItem(BaseModel):
    financial_year_start: int
    financial_year: str
    statutory_due_date: date
    due_date: date
    extended: bool
    session_count: int


class DueDateUpdate(BaseModel):
    due_date: date


class ReleaseHoldRequest(BaseModel):
    disposal_date: date = Field(description="Date the proceeding was finally disposed of")


class FormerUserItem(BaseModel):
    user_id: UUID
    full_name: str
    email: str
    role: str
    deactivated_on: date
    remove_after: date
    due: bool
    basis: str


class RetentionOverview(BaseModel):
    today: date
    warning_days: int
    auto_delete_expired: bool
    default_retention_months: int
    expired: list[RetentionSessionItem]
    expiring: list[RetentionSessionItem]
    held: list[RetentionSessionItem]
    clients: list[RetentionClient]
    due_dates: list[DueDateItem]
    user_retention_months: int
    auth_link_keep_days: int
    former_users: list[FormerUserItem]


class RetentionSettingsUpdate(BaseModel):
    """Change one or both firm-level settings; omitted fields stay as they are."""

    auto_delete_expired: bool | None = None
    user_retention_months: int | None = Field(default=None, ge=MIN_USER_RETENTION_MONTHS, le=MAX_USER_RETENTION_MONTHS)


class AnonymiseUserRequest(BaseModel):
    reason: str = Field(max_length=500)

    _reason = field_validator("reason")(classmethod(lambda cls, v: _required_text(v)))


class ClientRetentionUpdate(BaseModel):
    retention_months: int = Field(ge=MIN_RETENTION_MONTHS, le=MAX_RETENTION_MONTHS)


class LegalHoldRequest(BaseModel):
    reason: str = Field(max_length=500)

    _reason = field_validator("reason")(classmethod(lambda cls, v: _required_text(v)))


class DeleteSessionsRequest(BaseModel):
    session_ids: list[UUID] = Field(min_length=1, max_length=500)
    reason: str = Field(max_length=500)

    _reason = field_validator("reason")(classmethod(lambda cls, v: _required_text(v)))


class DeletionResult(BaseModel):
    sessions: int
    pr_records: int
    gstr2b_records: int
    match_results: int
    records: int
