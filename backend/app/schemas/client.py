"""Pydantic schemas for the firm's clients."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_gstin(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().upper().replace(" ", "")
    return value or None


class ClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=20)

    _gstin = field_validator("gstin")(classmethod(lambda cls, v: _clean_gstin(v)))

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Client name must be at least 2 characters")
        return value


class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=20)
    is_active: bool | None = None

    _gstin = field_validator("gstin")(classmethod(lambda cls, v: _clean_gstin(v)))


class ClientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    gstin: str | None
    is_active: bool
    created_at: datetime
    retention_months: int = 72
    session_count: int = 0
    latest_period: str | None = None  # "MM/YYYY" of the most recent session
