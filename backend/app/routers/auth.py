"""Authentication router: login, token issuance, user profile, and password rotation."""

from datetime import datetime, timedelta, timezone
import json
from typing import Annotated, Optional
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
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
from app.models.user import User, UserRole
from app.models.auth_token import PURPOSE_PASSWORD_RESET, PURPOSE_VERIFY_EMAIL
from app.schemas.auth import (
    AuthOptions,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    MessageResponse,
    ResetPasswordRequest,
    VerifyEmailRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserSummary,
)
from app.services.audit_service import client_ip, write_audit_log
from app.services.ingestion.normalizer import validate_gstin
from app.services.account_tokens import (
    issue_token,
    redeem_token,
    reset_email_bundle,
    verify_email_bundle,
)
from app.services.email import send_email
from app.services.login_throttle import login_throttle, reset_throttle, signup_throttle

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
        email_verified=user.email_verified_at is not None,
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
    inactive_match = None
    if not candidates:
        burn_password_check()
    for candidate in candidates:
        if verify_password(password, candidate.hashed_password):
            if candidate.is_active:
                user = candidate
                break
            if inactive_match is None:
                inactive_match = candidate

    if user is None and inactive_match is not None:
        login_throttle.record_failure(ip, email)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")
    if user is None:
        login_throttle.record_failure(ip, email)
        raise _INVALID_CREDENTIALS

    login_throttle.reset(ip, email)
    return _issue_token(user)


def _issue_token(user: User) -> TokenResponse:
    not_before_us: Optional[int] = None
    if user.password_changed_at is not None:
        changed = user.password_changed_at
        if changed.tzinfo is None:
            changed = changed.replace(tzinfo=timezone.utc)
        changed_us = int(changed.replace(microsecond=0).timestamp()) * 1_000_000 + changed.microsecond
        not_before_us = changed_us + 1
    token = create_access_token(
        data={"sub": str(user.id), "tenant_id": str(user.tenant_id), "role": user.role.value},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        not_before_us=not_before_us,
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


@router.get("/options", response_model=AuthOptions, summary="Public login-screen options")
async def auth_options() -> AuthOptions:
    """Tells the login screen whether to offer "Create account"."""
    return AuthOptions(self_registration=settings.self_registration_enabled)


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new firm and its first Admin (sign-up)",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    background: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Register a new firm (tenant) with the caller as its Admin, and sign them in.

    Staff of an existing firm cannot self-join it; that firm's Admin adds them instead.
    An email already used by any account cannot be registered again (sign in instead).
    """
    if not settings.self_registration_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sign-up is disabled on this server. Ask your firm's administrator for an account.",
        )

    ip = client_ip(request) or "unknown"
    retry_after = signup_throttle.retry_after(ip, "signup")
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many sign-up attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    signup_throttle.record_failure(ip, "signup")  # counts every attempt

    gstin = (payload.firm_gstin or "").strip().upper() or None
    if gstin and not validate_gstin(gstin):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid firm GSTIN format")

    email = payload.email.strip().lower()
    existing = await db.execute(select(User.id).where(func.lower(User.email) == email).limit(1))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in instead.",
        )

    tenant = Tenant(name=payload.firm_name.strip(), gstin=gstin, is_active=True)
    db.add(tenant)
    await db.flush()
    user = User(
        tenant_id=tenant.id,
        email=email,
        hashed_password=get_password_hash(payload.password),
        full_name=payload.full_name.strip(),
        role=UserRole.ADMIN,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    await write_audit_log(
        db,
        tenant_id=tenant.id,
        user_id=user.id,
        user_email=user.email,
        action=AuditAction.USER_CREATED,
        entity_type="User",
        entity_id=user.id,
        new_value={"email": user.email, "role": user.role.value, "via": "self_registration", "firm": tenant.name},
        ip_address=ip,
    )
    raw = await issue_token(db, user, PURPOSE_VERIFY_EMAIL, ip)
    await db.commit()
    await db.refresh(user)
    subject, body, html_body = verify_email_bundle(user, tenant.name, raw)
    background.add_task(send_email, user.email, subject, body, html_body)
    return _issue_token(user)


@router.get("/me", response_model=UserSummary, summary="Retrieve authenticated user profile")
async def get_my_profile(current_user: Annotated[User, Depends(get_current_user)]) -> UserSummary:
    """Return identity and tenant metadata for the authenticated user."""
    return _summary(current_user)


@router.post("/change-password", response_model=TokenResponse, summary="Update account password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> TokenResponse:
    """Change the password after verifying the current one.

    All existing sign-ins (other browsers/devices) are logged out; a fresh token for this
    browser is returned.
    """
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password verification failed")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must differ from the current one")

    current_user.hashed_password = get_password_hash(payload.new_password)
    current_user.password_changed_at = datetime.now(timezone.utc)

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.USER_UPDATED,
        entity_type="User",
        entity_id=current_user.id,
        old_value={"action": "password_change_requested"},
        new_value={"action": "password_changed", "other_sessions_signed_out": True},
        ip_address=client_ip(request),
    )
    await db.commit()
    return _issue_token(current_user)


_FORGOT_REPLY = "If an account exists for this email, we have sent a link to reset the password. Check your inbox and spam folder."
_INVALID_LINK = "This link is invalid or has expired. Please request a new one."


@router.post("/forgot-password", response_model=MessageResponse, summary="Email a password-reset link")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    background: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Always gives the same answer, whether or not the email has an account. Emails are sent
    after the response, so its timing doesn't reveal that either."""
    email = payload.email.strip().lower()
    ip = client_ip(request) or "unknown"
    if reset_throttle.retry_after(ip, email):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many reset requests. Please try again later.",
        )
    reset_throttle.record_failure(ip, email)

    rows = (
        await db.execute(
            select(User, Tenant.name)
            .join(Tenant, Tenant.id == User.tenant_id)
            .where(func.lower(User.email) == email, User.is_active.is_(True), Tenant.is_active.is_(True))
        )
    ).all()
    for user, firm in rows:
        raw = await issue_token(db, user, PURPOSE_PASSWORD_RESET, ip)
        subject, body, html_body = reset_email_bundle(user, firm, raw)
        background.add_task(send_email, user.email, subject, body, html_body)
    await db.commit()
    return MessageResponse(message=_FORGOT_REPLY)


@router.post("/reset-password", response_model=TokenResponse, summary="Set a new password from an emailed link")
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Redeem a reset link: sets the new password, signs out every other session and signs in."""
    user = await redeem_token(db, payload.token, PURPOSE_PASSWORD_RESET)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_LINK)
    user.hashed_password = get_password_hash(payload.new_password)
    user.password_changed_at = datetime.now(timezone.utc)
    # Receiving the reset email proves the address works.
    if user.email_verified_at is None:
        user.email_verified_at = user.password_changed_at
    await write_audit_log(
        db,
        tenant_id=user.tenant_id,
        user_id=user.id,
        user_email=user.email,
        action=AuditAction.USER_UPDATED,
        entity_type="User",
        entity_id=user.id,
        new_value={"action": "password_reset_via_email", "other_sessions_signed_out": True},
        ip_address=client_ip(request),
    )
    await db.commit()
    login_throttle.reset(client_ip(request) or "unknown", user.email)
    return _issue_token(user)


@router.post("/verify-email", response_model=MessageResponse, summary="Confirm an email address from an emailed link")
async def confirm_email(
    payload: VerifyEmailRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    user = await redeem_token(db, payload.token, PURPOSE_VERIFY_EMAIL)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_LINK)
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)
        await write_audit_log(
            db,
            tenant_id=user.tenant_id,
            user_id=user.id,
            user_email=user.email,
            action=AuditAction.USER_UPDATED,
            entity_type="User",
            entity_id=user.id,
            new_value={"action": "email_verified"},
            ip_address=client_ip(request),
        )
    await db.commit()
    return MessageResponse(message="Thank you, your email address is confirmed.")


@router.post("/resend-verification", response_model=MessageResponse, summary="Send the confirmation email again")
async def resend_verification(
    request: Request,
    background: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    if current_user.email_verified_at is not None:
        return MessageResponse(message="Your email address is already confirmed.")
    ip = client_ip(request) or "unknown"
    retry_after = reset_throttle.retry_after(ip, f"verify:{current_user.email}")
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait before requesting another email.",
            headers={"Retry-After": str(retry_after)},
        )
    reset_throttle.record_failure(ip, f"verify:{current_user.email}")
    firm = (
        await db.execute(select(Tenant.name).where(Tenant.id == current_user.tenant_id, Tenant.is_active.is_(True)))
    ).scalar_one_or_none()
    if firm is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization account is inactive")
    raw = await issue_token(db, current_user, PURPOSE_VERIFY_EMAIL, ip)
    await db.commit()
    subject, body, html_body = verify_email_bundle(current_user, firm, raw)
    background.add_task(send_email, current_user.email, subject, body, html_body)
    return MessageResponse(message=f"We have sent a new confirmation link to {current_user.email}.")
