"""Authentication router for login, token issuance, user profile, and password rotation."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies.auth import (
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from app.models.audit import AuditAction
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    TokenResponse,
    UserSummary,
)
from app.services.audit_service import write_audit_log

router = APIRouter()


@router.post("/token", response_model=TokenResponse, summary="Obtain JWT access token")
async def login_for_token(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Authenticate credentials and issue a signed JWT access token.

    Accepts both JSON payloads ({email, password}) and OAuth2 Form data (username, password).
    """
    content_type = request.headers.get("content-type", "").lower()
    email = ""
    password = ""

    # 1. Attempt JSON parsing if content-type suggests JSON
    if "application/json" in content_type:
        try:
            body = await request.json()
            if isinstance(body, dict):
                email = str(body.get("email") or body.get("username") or "").strip().lower()
                password = str(body.get("password") or "")
        except Exception:
            pass

    # 2. Attempt Form parsing if not yet resolved
    if not email or not password:
        try:
            form = await request.form()
            email = str(form.get("username") or form.get("email") or "").strip().lower()
            password = str(form.get("password") or "")
        except Exception:
            pass

    # 3. Fallback: try raw body parsing
    if not email or not password:
        try:
            raw_body = await request.body()
            import json
            try:
                data = json.loads(raw_body)
                if isinstance(data, dict):
                    email = str(data.get("email") or data.get("username") or "").strip().lower()
                    password = str(data.get("password") or "")
            except Exception:
                from urllib.parse import parse_qs
                data = parse_qs(raw_body.decode("utf-8", errors="ignore"))
                email = (data.get("username", [""])[0] or data.get("email", [""])[0]).strip().lower()
                password = data.get("password", [""])[0]
        except Exception:
            pass

    if not email or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email and password are required",
        )

    # Multi-tenant query: case-insensitive email lookup across tenants
    query = select(User).where(func.lower(User.email) == email.lower())
    result = await db.execute(query)
    matching_users = result.scalars().all()

    if not matching_users:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Match user by password verify across candidates
    user = None
    for candidate in matching_users:
        if verify_password(password, candidate.hashed_password):
            user = candidate
            break

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": str(user.id), "tenant_id": str(user.tenant_id), "role": user.role.value},
        expires_delta=expires_delta,
    )

    user_summary = UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        tenant_id=user.tenant_id,
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=user_summary,
    )


@router.post("/login", response_model=TokenResponse, summary="JSON login endpoint")
async def json_login(
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Convenience JSON login endpoint identical to /token."""
    email = payload.email.strip().lower()
    query = select(User).where(func.lower(User.email) == email.lower())
    result = await db.execute(query)
    matching_users = result.scalars().all()

    if not matching_users:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = None
    for candidate in matching_users:
        if verify_password(payload.password, candidate.hashed_password):
            user = candidate
            break

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": str(user.id), "tenant_id": str(user.tenant_id), "role": user.role.value},
        expires_delta=expires_delta,
    )

    user_summary = UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        tenant_id=user.tenant_id,
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=user_summary,
    )


@router.get("/me", response_model=UserSummary, summary="Retrieve authenticated user profile")
async def get_my_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserSummary:
    """Return identity and tenant metadata for current authenticated user."""
    return UserSummary(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role.value,
        tenant_id=current_user.tenant_id,
    )


@router.post("/change-password", summary="Update account password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
):
    """Change current user's password after verifying existing password."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password verification failed",
        )

    current_user.hashed_password = get_password_hash(payload.new_password)

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.USER_UPDATED,
        entity_type="User",
        entity_id=current_user.id,
        old_value={"action": "password_change_requested"},
        new_value={"action": "password_changed"},
        ip_address=request.client.host if request.client else None,
    )

    await db.commit()
    return {"message": "Password updated successfully"}
