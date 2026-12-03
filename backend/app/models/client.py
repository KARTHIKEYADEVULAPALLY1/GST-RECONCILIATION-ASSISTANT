"""Client (the CA firm's customer): a business whose GST reconciliation the firm performs."""

from typing import TYPE_CHECKING
import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

DEFAULT_RETENTION_MONTHS = 72

if TYPE_CHECKING:
    from app.models.reconciliation import ReconciliationSession
    from app.models.tenant import Tenant


class Client(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A client of the firm (tenant). Reconciliation sessions are per client per month.

    ``gstin`` is optional (a client can be added before its GSTIN is known) but, when set,
    is unique within the firm and is used to verify uploaded GSTR-2B statements.
    """

    __tablename__ = "clients"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # How long this client's reconciliation data is kept, counted from the end of each
    # session's tax period (see app.services.retention). 72 = the GST record-keeping period.
    retention_months: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_RETENTION_MONTHS, server_default=text(str(DEFAULT_RETENTION_MONTHS)), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "gstin", name="uq_client_tenant_gstin"),
        Index("ix_clients_tenant", "tenant_id"),
    )

    tenant: Mapped["Tenant"] = relationship("Tenant", back_populates="clients")
    sessions: Mapped[list["ReconciliationSession"]] = relationship(
        "ReconciliationSession", back_populates="client"
    )
