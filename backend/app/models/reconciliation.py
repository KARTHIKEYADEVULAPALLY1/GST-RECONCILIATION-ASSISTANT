"""Reconciliation models: sessions, PR records, GSTR-2B records, and match results."""

from datetime import date, datetime
from decimal import Decimal
import enum
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.client import Client
    from app.models.tenant import Tenant
    from app.models.user import User


class SessionStatus(str, enum.Enum):
    """Lifecycle statuses for a reconciliation session."""

    DRAFT = "draft"
    FILES_UPLOADED = "files_uploaded"
    VALIDATION_PENDING = "validation_pending"
    MATCHING_IN_PROGRESS = "matching_in_progress"
    REVIEW_PENDING = "review_pending"
    COMPLETED = "completed"


class MatchStatus(str, enum.Enum):
    """Detailed matching disposition between PR and GSTR-2B records."""

    MATCHED = "matched"
    AMOUNT_MISMATCH = "amount_mismatch"
    INVOICE_NO_MISMATCH = "invoice_no_mismatch"
    PR_ONLY = "pr_only"
    GSTR2B_ONLY = "gstr2b_only"
    DUPLICATE_IN_PR = "duplicate_in_pr"
    DUPLICATE_IN_GSTR2B = "duplicate_in_gstr2b"
    MANUALLY_LINKED = "manually_linked"
    ACCEPTED_BY_REVIEWER = "accepted_by_reviewer"
    REJECTED_BY_REVIEWER = "rejected_by_reviewer"
    MATCHED_WITH_TOLERANCE = "matched_with_tolerance"


# Statuses written by reviewer actions (never produced by the matching engine itself).
REVIEW_STATUSES: frozenset[MatchStatus] = frozenset({
    MatchStatus.ACCEPTED_BY_REVIEWER,
    MatchStatus.REJECTED_BY_REVIEWER,
    MatchStatus.MANUALLY_LINKED,
})

# Reporting categories derived from the engine verdict (``MatchResult.original_status``).
CATEGORY_STATUSES: dict[str, tuple[MatchStatus, ...]] = {
    "matched": (MatchStatus.MATCHED, MatchStatus.MATCHED_WITH_TOLERANCE),
    "amount_mismatch": (MatchStatus.AMOUNT_MISMATCH, MatchStatus.INVOICE_NO_MISMATCH),
    "pr_only": (MatchStatus.PR_ONLY,),
    "gstr2b_only": (MatchStatus.GSTR2B_ONLY,),
    "duplicates": (MatchStatus.DUPLICATE_IN_PR, MatchStatus.DUPLICATE_IN_GSTR2B),
}


def category_for_status(status: "MatchStatus | None") -> str:
    """Map an engine status to its reporting category ('matched', 'pr_only', ...)."""
    for category, statuses in CATEGORY_STATUSES.items():
        if status in statuses:
            return category
    return "matched"


class ReconciliationSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Monthly GST reconciliation for one client of a tenant (firm)."""

    __tablename__ = "reconciliation_sessions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        # NO ACTION (checked at end of statement): a client with sessions can't be deleted on
        # its own, but deleting a whole tenant cascades to both tables cleanly.
        ForeignKey("clients.id"),
        nullable=False,
    )
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[SessionStatus] = mapped_column(
        SQLEnum(SessionStatus, name="session_status", values_callable=lambda obj: [e.value for e in obj]),
        default=SessionStatus.DRAFT,
        nullable=False,
    )
    pr_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    gstr2b_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pr_record_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gstr2b_record_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Rupee tolerance used by the most recent matching run (kept for audit/reporting).
    match_tolerance: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    # Row-level rejections from the latest upload of each file (capped list of dicts).
    pr_import_errors: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"), nullable=True
    )
    gstr2b_import_errors: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"), nullable=True
    )
    # Legal hold: a held session is never deleted, manually or by the retention job.
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    legal_hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    legal_hold_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    legal_hold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Date the proceeding behind a released hold was finally disposed of. Section 36: records
    # are kept for at least one year after that, even when normal retention has ended.
    hold_disposal_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        UniqueConstraint("client_id", "period_month", "period_year", name="uq_session_client_period"),
        Index("ix_session_tenant", "tenant_id"),
        Index("ix_session_client", "client_id"),
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="sessions")
    # Every session has a client (NOT NULL), so an INNER join is correct and lets
    # PostgreSQL apply row locks (FOR UPDATE) to the joined query.
    client: Mapped["Client"] = relationship("Client", back_populates="sessions", lazy="joined", innerjoin=True)

    @property
    def client_name(self) -> str | None:
        return self.client.name if self.client is not None else None

    @property
    def client_gstin(self) -> str | None:
        return self.client.gstin if self.client is not None else None
    creator: Mapped["User"] = relationship("User", foreign_keys=[created_by])
    pr_records: Mapped[list["PRRecord"]] = relationship(
        "PRRecord",
        back_populates="session",
        cascade="all, delete-orphan",
    )
    gstr2b_records: Mapped[list["GSTR2BRecord"]] = relationship(
        "GSTR2BRecord",
        back_populates="session",
        cascade="all, delete-orphan",
    )
    match_results: Mapped[list["MatchResult"]] = relationship(
        "MatchResult",
        back_populates="session",
        cascade="all, delete-orphan",
    )


class PRRecord(UUIDPrimaryKeyMixin, Base):
    """Purchase Register entry imported from client accounting books."""

    __tablename__ = "pr_records"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reconciliation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    supplier_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_number_normalized: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    igst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    cess: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    total_tax: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    raw_data: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_pr_session_gstin_invno", "session_id", "supplier_gstin", "invoice_number_normalized"),
    )

    session: Mapped["ReconciliationSession"] = relationship("ReconciliationSession", back_populates="pr_records")
    tenant: Mapped["Tenant"] = relationship("Tenant")


class GSTR2BRecord(UUIDPrimaryKeyMixin, Base):
    """Official auto-drafted ITC statement record from GST portal."""

    __tablename__ = "gstr2b_records"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reconciliation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_sheet: Mapped[str | None] = mapped_column(String(100), nullable=True)
    supplier_gstin: Mapped[str] = mapped_column(String(15), nullable=False)
    supplier_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invoice_number: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_number_normalized: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    itc_availability: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Reviewer's explicit IMS decision (accept / reject / pending); NULL = use the recommendation.
    ims_action: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ims_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ims_updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    ims_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    document_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reverse_charge: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    place_of_supply: Mapped[str | None] = mapped_column(String(100), nullable=True)
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    igst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    cess: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    total_tax: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    raw_data: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"),
        nullable=True,
    )

    __table_args__ = (
        Index("ix_gstr2b_session_gstin_invno", "session_id", "supplier_gstin", "invoice_number_normalized"),
    )

    session: Mapped["ReconciliationSession"] = relationship("ReconciliationSession", back_populates="gstr2b_records")
    tenant: Mapped["Tenant"] = relationship("Tenant")


class MatchResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Reconciliation match comparison row linking PR and GSTR-2B."""

    __tablename__ = "match_results"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reconciliation_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pr_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("pr_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    gstr2b_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gstr2b_records.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    match_status: Mapped[MatchStatus] = mapped_column(
        SQLEnum(MatchStatus, name="match_status", values_callable=lambda obj: [e.value for e in obj]),
        nullable=False,
    )
    # Verdict produced by the matching engine. Unlike ``match_status`` it is never overwritten
    # by reviewer actions, so summaries and report tabs keep each record in its true category.
    original_status: Mapped[MatchStatus | None] = mapped_column(
        SQLEnum(
            MatchStatus,
            name="match_status",
            values_callable=lambda obj: [e.value for e in obj],
            create_type=False,
        ),
        nullable=True,
    )
    taxable_diff: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    tax_diff: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    mismatch_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_match_results_session_status", "session_id", "match_status"),
        Index("ix_match_results_session_original", "session_id", "original_status"),
    )

    session: Mapped["ReconciliationSession"] = relationship("ReconciliationSession", back_populates="match_results")
    tenant: Mapped["Tenant"] = relationship("Tenant")
    pr_record: Mapped["PRRecord | None"] = relationship("PRRecord", foreign_keys=[pr_record_id])
    gstr2b_record: Mapped["GSTR2BRecord | None"] = relationship("GSTR2BRecord", foreign_keys=[gstr2b_record_id])
    reviewer: Mapped["User | None"] = relationship("User", foreign_keys=[reviewed_by])
