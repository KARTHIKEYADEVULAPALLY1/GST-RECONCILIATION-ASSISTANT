"""Per-firm overrides of the GST annual return due date (for government extensions)."""

from datetime import date
import uuid

from sqlalchemy import Date, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class AnnualReturnDueDate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The annual return due date a firm uses for one financial year, when the government
    extended it beyond 31 December after the year (see app.services.retention).

    ``financial_year_start`` is the calendar year the FY starts in: 2024 for FY 2024-25.
    The date may only ever move later than the statutory default or a previous override.
    """

    __tablename__ = "annual_return_due_dates"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    financial_year_start: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (UniqueConstraint("tenant_id", "financial_year_start", name="uq_due_date_tenant_fy"),)
