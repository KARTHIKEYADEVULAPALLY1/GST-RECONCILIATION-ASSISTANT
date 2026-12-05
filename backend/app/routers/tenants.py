"""Tenant administration router for organization configuration and user management."""

from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies.auth import (
    get_current_user,
    get_password_hash,
    require_admin,
)
from app.models.audit import AuditAction
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.schemas.auth import (
    TenantCreate,
    TenantResponse,
    TenantUpdate,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.ingestion.normalizer import validate_gstin
from app.services.login_throttle import signup_throttle

router = APIRouter()


@router.post("/", response_model=TenantResponse, status_code=status.HTTP_201_CREATED, summary="Create new tenant")
async def create_tenant(
    payload: TenantCreate,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantResponse:
    """Provision a new tenant organization.

    Follows the same switch as sign-up (``settings.self_registration_enabled``). Prefer
    ``POST /api/auth/register``, which also creates the firm's first Admin and signs them in.
    """
    if not settings.self_registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant self-registration is disabled on this server",
        )
    ip = client_ip(request) or "unknown"
    retry_after = signup_throttle.retry_after(ip, "signup")
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many sign-up attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    signup_throttle.record_failure(ip, "signup")
    if payload.gstin and not validate_gstin(payload.gstin):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid GSTIN format",
        )

    tenant = Tenant(
        name=payload.name.strip(),
        gstin=payload.gstin.strip().upper() if payload.gstin else None,
        is_active=True,
    )
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)

    return TenantResponse.model_validate(tenant)


@router.get("/me", response_model=TenantResponse, summary="Get current tenant info")
async def get_my_tenant(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantResponse:
    """Retrieve details for the active authenticated user's tenant organization."""
    query = select(Tenant).where(Tenant.id == current_user.tenant_id)
    result = await db.execute(query)
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return TenantResponse.model_validate(tenant)


@router.patch("/me", response_model=TenantResponse, summary="Update tenant settings")
async def update_my_tenant(
    payload: TenantUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> TenantResponse:
    """Update tenant organization profile (Admin only)."""
    query = select(Tenant).where(Tenant.id == current_user.tenant_id)
    result = await db.execute(query)
    tenant = result.scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    old_values = {"name": tenant.name, "gstin": tenant.gstin}
    if payload.name is not None:
        tenant.name = payload.name.strip()
    if payload.gstin is not None:
        if payload.gstin and not validate_gstin(payload.gstin):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid GSTIN format")
        tenant.gstin = payload.gstin.strip().upper() if payload.gstin else None

    new_values = {"name": tenant.name, "gstin": tenant.gstin}

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.USER_UPDATED,
        entity_type="Tenant",
        entity_id=tenant.id,
        old_value=old_values,
        new_value=new_values,
        ip_address=client_ip(request),
    )

    await db.commit()
    await db.refresh(tenant)
    return TenantResponse.model_validate(tenant)


@router.post("/me/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED, summary="Create user in tenant")
async def create_user_in_tenant(
    payload: UserCreate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> UserResponse:
    """Create a new user within the authenticated tenant (Admin only)."""
    email_clean = payload.email.strip().lower()

    # Check for existing user in tenant
    query = select(User).where(User.tenant_id == current_user.tenant_id, func.lower(User.email) == email_clean)
    result = await db.execute(query)
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email address already exists in this organization",
        )

    new_user = User(
        tenant_id=current_user.tenant_id,
        email=email_clean,
        hashed_password=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole(payload.role),
        is_active=True,
        # The administrator vouches for the address; no confirmation email is needed.
        email_verified_at=datetime.now(timezone.utc),
    )
    db.add(new_user)
    await db.flush()

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.USER_CREATED,
        entity_type="User",
        entity_id=new_user.id,
        new_value={"email": new_user.email, "role": new_user.role.value, "full_name": new_user.full_name},
        ip_address=client_ip(request),
    )

    await db.commit()
    await db.refresh(new_user)
    return UserResponse.model_validate(new_user)


@router.get("/me/users", response_model=list[UserResponse], summary="List users in tenant")
async def list_users_in_tenant(
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[UserResponse]:
    """List all user accounts scoped to the current tenant (Admin only)."""
    query = select(User).where(User.tenant_id == current_user.tenant_id).order_by(User.created_at.desc())
    result = await db.execute(query)
    users = result.scalars().all()
    return [UserResponse.model_validate(u) for u in users]


@router.patch("/me/users/{user_id}", response_model=UserResponse, summary="Update a user's role or status")
async def update_user_in_tenant(
    user_id: UUID,
    payload: UserUpdate,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> UserResponse:
    """Change role, active flag or name of a user in the same tenant (Admin only).

    Admins cannot demote or deactivate themselves, so a tenant can never lock itself out.
    """
    user = (
        await db.execute(select(User).where(User.id == user_id, User.tenant_id == current_user.tenant_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.id == current_user.id and (
        (payload.role is not None and payload.role != UserRole.ADMIN.value) or payload.is_active is False
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot demote or deactivate your own account",
        )

    if user.anonymised_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This former user's details have been removed; the account can't be changed or reactivated",
        )

    old_values = {"role": user.role.value, "is_active": user.is_active, "full_name": user.full_name}
    if payload.role is not None:
        user.role = UserRole(payload.role)
    if payload.is_active is not None and payload.is_active != user.is_active:
        user.is_active = payload.is_active
        # The user retention period is counted from the latest deactivation.
        user.deactivated_at = None if payload.is_active else datetime.now(timezone.utc)
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    new_values = {"role": user.role.value, "is_active": user.is_active, "full_name": user.full_name}

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.USER_UPDATED,
        entity_type="User",
        entity_id=user.id,
        old_value=old_values,
        new_value=new_values,
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)
