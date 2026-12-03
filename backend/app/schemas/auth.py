"""Pydantic v2 schemas for authentication, users, and tenants."""

from datetime import datetime
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserSummary(BaseModel):
    """User profile summary returned in authentication responses."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    role: str
    tenant_id: UUID
    email_verified: bool = True


class LoginRequest(BaseModel):
    """Payload for user authentication."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    """JWT bearer token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary


class RegisterRequest(BaseModel):
    """Sign-up payload: creates a new firm (tenant) and its first Admin user."""

    firm_name: str = Field(min_length=2, max_length=255)
    firm_gstin: str | None = Field(default=None, max_length=15)
    full_name: str = Field(min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class AuthOptions(BaseModel):
    """Public settings the login screen needs before anyone is signed in."""

    self_registration: bool


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class MessageResponse(BaseModel):
    message: str


class ChangePasswordRequest(BaseModel):
    """Payload to update current user password."""

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class UserCreate(BaseModel):
    """Payload to create a new user inside a tenant."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    role: Literal["admin", "reviewer", "viewer"] = "reviewer"


class UserUpdate(BaseModel):
    """Admin payload to change a user's role, status or name."""

    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    role: Literal["admin", "reviewer", "viewer"] | None = None
    is_active: bool | None = None


class UserResponse(BaseModel):
    """Detailed user profile response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    # Plain str: an anonymised account's placeholder address uses the reserved .invalid domain.
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    deactivated_at: datetime | None = None
    anonymised_at: datetime | None = None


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
