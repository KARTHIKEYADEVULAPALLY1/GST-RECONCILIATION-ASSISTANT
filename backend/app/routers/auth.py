"""Authentication router: login, token issuance, user profile, and password rotation."""

from datetime import timedelta
import json
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies.auth import (
    burn_password_check,
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from app.models.audit import AuditAction
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    TokenResponse,
    UserSummary,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.login_throttle import login_throttle

router = APIRouter()

_INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect email or password",
    headers={"WWW-Authenticate": "Bearer"},
)


def _summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        tenant_id=user.tenant_id,
    )


async def _authenticate(db: AsyncSession, request: Request, email: str, password: str) -> TokenResponse:
    """Shared credential check for /token and /login (throttled, timing-safe)."""
    email = email.strip().lower()
    ip = client_ip(request) or "unknown"

    retry_after = login_throttle.retry_after(ip, email)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    # The same email may exist in several tenants (CA staff serving multiple firms);
    # only active accounts in active tenants can log in.
    query = (
        select(User)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(func.lower(User.email) == email, Tenant.is_active.is_(True))
        .order_by(User.created_at)
    )
    candidates = (await db.execute(query)).scalars().all()

    user = None
    if not candidates:
        burn_password_check()
    for candidate in candidates:
        if verify_password(password, candidate.hashed_password):
            user = candidate
            break

    if user is None:
        login_throttle.record_failure(ip, email)
        raise _INVALID_CREDENTIALS
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")

    login_throttle.reset(ip, email)
    token = create_access_token(
        data={"sub": str(user.id), "tenant_id": str(user.tenant_id), "role": user.role.value},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=_summary(user),
    )


async def _read_credentials(request: Request) -> tuple[str, str]:
    """Accept OAuth2 form data (username/password) or a JSON body ({email, password})."""
    content_type = request.headers.get("content-type", "").lower()
    raw = await request.body()
    data: dict = {}
    if "application/json" in content_type:
        try:
            parsed = json.loads(raw or b"{}")
            data = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            data = {}
    else:
        parsed_qs = parse_qs(raw.decode("utf-8", errors="ignore"))
        data = {k: v[0] for k, v in parsed_qs.items() if v}
    email = str(data.get("username") or data.get("email") or "")
    password = str(data.get("password") or "")
    return email, password


@router.post("/token", response_model=TokenResponse, summary="Obtain JWT access token (OAuth2 form or JSON)")
async def login_for_token(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Authenticate and issue a signed JWT. Used by Swagger's *Authorize* button and the SPA."""
    email, password = await _read_credentials(request)
    if not email or not password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email and password are required")
    try:
        creds = LoginRequest(email=email.strip(), password=password)
    except ValidationError:
        burn_password_check()
        raise _INVALID_CREDENTIALS from None
    return await _authenticate(db, request, creds.email, creds.password)


@router.post("/login", response_model=TokenResponse, summary="JSON login endpoint")
async def json_login(
    payload: LoginRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """JSON login, identical to /token."""
    return await _authenticate(db, request, payload.email, payload.password)


@router.get("/me", response_model=UserSummary, summary="Retrieve authenticated user profile")
async def get_my_profile(current_user: Annotated[User, Depends(get_current_user)]) -> UserSummary:
    """Return identity and tenant metadata for the authenticated user."""
    return _summary(current_user)


@router.post("/change-password", summary="Update account password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
):
    """Change the current user's password after verifying the existing password."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password verification failed")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must differ from the current one")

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
        ip_address=client_ip(request),
    )
    await db.commit()
    return {"message": "Password updated successfully"}
