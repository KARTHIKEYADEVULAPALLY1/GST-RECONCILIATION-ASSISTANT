"""Tenant administration router for organization configuration and user management."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
)
from app.services.audit_service import write_audit_log
from app.services.ingestion.normalizer import validate_gstin

router = APIRouter()


@router.post("/", response_model=TenantResponse, status_code=status.HTTP_201_CREATED, summary="Create new tenant")
async def create_tenant(
    payload: TenantCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TenantResponse:
    """Provision a new tenant organization (e.g., during onboarding or initial setup)."""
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
        ip_address=request.client.host if request.client else None,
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
    query = select(User).where(User.tenant_id == current_user.tenant_id, User.email == email_clean)
    result = await db.execute(query)
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email address already exists in this organization",
        )

    new_user = User(
        tenant_id=current_user.tenant_id,
        email=email_clean,
        hashed_password=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole(payload.role),
        is_active=True,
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
        ip_address=request.client.host if request.client else None,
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
