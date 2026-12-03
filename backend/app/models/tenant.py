"""Tenant ORM model representing multi-tenant organizations."""

from typing import TYPE_CHECKING
from sqlalchemy import Boolean, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.client import Client
    from app.models.user import User
    from app.models.reconciliation import ReconciliationSession


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant organization entity."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Daily job deletes sessions past retention (not on legal hold). Off unless an Admin turns it on.
    auto_delete_expired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)

    # Relationships
    users: Mapped[list["User"]] = relationship(
        "User",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    clients: Mapped[list["Client"]] = relationship(
        "Client",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    sessions: Mapped[list["ReconciliationSession"]] = relationship(
        "ReconciliationSession",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
