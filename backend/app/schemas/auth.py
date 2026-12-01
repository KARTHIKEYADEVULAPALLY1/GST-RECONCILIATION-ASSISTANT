"""Pydantic v2 schemas for authentication, users, and tenants."""

from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserSummary(BaseModel):
    """User profile summary returned in authentication responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    role: str
    tenant_id: UUID


class LoginRequest(BaseModel):
    """Payload for user authentication."""

    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """JWT bearer token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary


class ChangePasswordRequest(BaseModel):
    """Payload to update current user password."""

    current_password: str
    new_password: str = Field(min_length=8)


class UserCreate(BaseModel):
    """Payload to create a new user inside a tenant."""

    email: EmailStr
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=2, max_length=255)
    role: str = Field(default="reviewer", pattern="^(admin|reviewer|viewer)$")


class UserResponse(BaseModel):
    """Detailed user profile response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class TenantCreate(BaseModel):
    """Payload for provisioning a new tenant."""

    name: str = Field(min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)


class TenantUpdate(BaseModel):
    """Payload for updating existing tenant profile."""

    name: str | None = Field(default=None, min_length=2, max_length=255)
    gstin: str | None = Field(default=None, max_length=15)


class TenantResponse(BaseModel):
    """Tenant organization representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    gstin: str | None
    is_active: bool
    created_at: datetime
