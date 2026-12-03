"""Append-only audit log model for enterprise compliance and traceability."""

from datetime import datetime
import enum
from typing import Any
import uuid

from sqlalchemy import (
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Index,
    JSON,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import UUIDPrimaryKeyMixin


class AuditAction(str, enum.Enum):
    """Categorized auditable user actions across the system."""

    SESSION_CREATED = "session_created"
    FILE_UPLOADED = "file_uploaded"
    MATCHING_STARTED = "matching_started"
    MATCHING_COMPLETED = "matching_completed"
    MATCH_ACCEPTED = "match_accepted"
    MATCH_REJECTED = "match_rejected"
    MANUAL_LINK_CREATED = "manual_link_created"
    REPORT_GENERATED = "report_generated"
    USER_CREATED = "user_created"
    USER_UPDATED = "user_updated"
    SESSION_COMPLETED = "session_completed"
    SESSION_REOPENED = "session_reopened"
    SESSION_DELETED = "session_deleted"
    MATCH_REVIEW_RESET = "match_review_reset"
    CLIENT_CREATED = "client_created"
    CLIENT_UPDATED = "client_updated"
    IMS_ACTION_SET = "ims_action_set"
    RETENTION_UPDATED = "retention_updated"
    LEGAL_HOLD_SET = "legal_hold_set"
    LEGAL_HOLD_RELEASED = "legal_hold_released"
    RETENTION_DELETED = "retention_deleted"
    USER_ANONYMISED = "user_anonymised"


class AuditLog(UUIDPrimaryKeyMixin, Base):
    """Append-only audit log for security, historical tracking, and compliance.

    Invariants:
    - Never inherits TimestampMixin (no updated_at column).
    - Rows must never be updated or deleted once committed.
    """

    __tablename__ = "audit_logs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Deliberately not a foreign key: entries outlive the session they describe. (A SET NULL
    # foreign key can't work here, because the append-only rule blocks the update.)
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    user_email: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[AuditAction] = mapped_column(
        SQLEnum(AuditAction, name="audit_action", values_callable=lambda obj: [e.value for e in obj]),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    old_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"),
        nullable=True,
    )
    new_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"),
        nullable=True,
    )
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_audit_logs_tenant_created", "tenant_id", created_at.desc()),
        Index("ix_audit_logs_session", "session_id"),
    )
