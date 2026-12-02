"""Issue and redeem single-use email tokens (password reset, email verification)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.auth_token import PURPOSE_PASSWORD_RESET, AuthToken
from app.models.user import User


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def issue_token(db: AsyncSession, user: User, purpose: str, ip: Optional[str]) -> str:
    """Create a new token (invalidating earlier unused ones of the same purpose); returns the raw token."""
    now = datetime.now(timezone.utc)
    await db.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None))
        .values(used_at=now)
    )
    lifetime = (
        timedelta(minutes=settings.PASSWORD_RESET_TOKEN_MINUTES)
        if purpose == PURPOSE_PASSWORD_RESET
        else timedelta(hours=settings.EMAIL_VERIFY_TOKEN_HOURS)
    )
    raw = secrets.token_urlsafe(32)
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=hash_token(raw), expires_at=now + lifetime, request_ip=ip))
    return raw


async def redeem_token(db: AsyncSession, raw: str, purpose: str) -> Optional[User]:
    """Mark a valid token used and return its (active) user, or None if invalid/expired/used."""
    if not raw or len(raw) > 200:
        return None
    token = (
        await db.execute(
            select(AuthToken).where(AuthToken.token_hash == hash_token(raw), AuthToken.purpose == purpose)
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if token is None or token.used_at is not None:
        return None
    expires = token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=timezone.utc)
    if expires < now:
        return None
    user = (await db.execute(select(User).where(User.id == token.user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        return None
    token.used_at = now
    return user


def reset_link(raw: str) -> str:
    return f"{settings.app_base_url}/reset-password?token={raw}"


def verify_link(raw: str) -> str:
    return f"{settings.app_base_url}/verify-email?token={raw}"


def reset_email(user: User, firm: str, raw: str) -> tuple[str, str]:
    minutes = settings.PASSWORD_RESET_TOKEN_MINUTES
    return (
        f"Reset your {settings.APP_NAME} password",
        f"Hello {user.full_name},\n\n"
        f"We received a request to reset the password for {user.email} ({firm}).\n"
        f"Open this link within {minutes} minutes to choose a new password:\n\n"
        f"{reset_link(raw)}\n\n"
        "The link can be used once. If you didn't ask for this, you can ignore this email; "
        "your password will not change.\n",
    )


def verify_email(user: User, firm: str, raw: str) -> tuple[str, str]:
    return (
        f"Confirm your email for {settings.APP_NAME}",
        f"Hello {user.full_name},\n\n"
        f"Please confirm that {user.email} is your email address for {firm}:\n\n"
        f"{verify_link(raw)}\n\n"
        f"The link is valid for {settings.EMAIL_VERIFY_TOKEN_HOURS} hours. "
        "If you didn't create this account, you can ignore this email.\n",
    )

