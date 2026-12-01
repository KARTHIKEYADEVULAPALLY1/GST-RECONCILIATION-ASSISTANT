"""Pydantic v2 schemas for audit log querying and reporting."""

from datetime import datetime
from typing import Any
from uuid import UUID
from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    """Immutable audit record response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_email: str
    action: str
    entity_type: str
    entity_id: UUID | None
    old_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    ip_address: str | None
    created_at: datetime


class PaginatedAuditLogs(BaseModel):
    """Paginated collection of audit log entries."""

    items: list[AuditLogResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
