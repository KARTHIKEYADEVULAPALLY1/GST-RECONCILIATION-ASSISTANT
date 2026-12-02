"""Schemas for IMS action recommendations and carry-forward."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ImsItem(BaseModel):
    gstr2b_record_id: UUID
    supplier_gstin: str
    supplier_name: str | None
    invoice_number: str
    invoice_date: date | None
    document_type: str | None
    taxable_value: Decimal
    total_tax: Decimal
    reverse_charge: bool
    action: str  # accept | reject | pending | not_in_ims
    recommended_action: str
    source: str  # override | reverse_charge | reviewer | engine | carry_forward
    reason: str
    warnings: list[str]
    override_action: str | None
    override_note: str | None
    override_at: datetime | None


class CarryForwardItem(BaseModel):
    origin_session_id: UUID
    origin_period: str
    supplier_gstin: str
    supplier_name: str | None
    invoice_number: str
    invoice_date: date | None
    taxable_value: Decimal
    total_tax: Decimal
    months_outstanding: int
    status: str  # found_this_month | still_missing
    found_record_id: UUID | None
    itc_deadline: date
    days_to_deadline: int
    deadline_status: str  # ok | due_soon | passed


class ImsSummary(BaseModel):
    accept: int
    reject: int
    pending: int
    not_in_ims: int


class ImsActionList(BaseModel):
    period_label: str
    client_name: str | None
    client_gstin: str | None
    summary: ImsSummary
    items: list[ImsItem]
    carry_forward: list[CarryForwardItem]


class ImsOverrideRequest(BaseModel):
    """``action=None`` clears the override and returns to the recommendation."""

    action: Literal["accept", "reject", "pending"] | None
    note: str | None = Field(default=None, max_length=1000)
