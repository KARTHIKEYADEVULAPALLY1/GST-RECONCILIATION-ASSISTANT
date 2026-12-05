"""Authentication and authorization dependencies: password hashing, JWT handling, role guards."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Optional
import uuid

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.middleware.tenant_context import set_current_tenant_id
from app.models.tenant import Tenant
from app.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

# bcrypt only uses the first 72 bytes of a password; truncate explicitly so behaviour is
# identical across bcrypt library versions (newer releases raise instead of truncating).
_BCRYPT_MAX_BYTES = 72


def _encode_password(password: str) -> bytes:
    return password.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def get_password_hash(password: str) -> str:
    """Generate a bcrypt hash for a password."""
    return bcrypt.hashpw(_encode_password(password), bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)).decode("ascii")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against a bcrypt hash. Never raises."""
    try:
        return bcrypt.checkpw(_encode_password(plain_password), hashed_password.encode("ascii"))
    except (ValueError, TypeError):
        return False


# Pre-computed hash used to keep login timing constant when the email does not exist.
_DUMMY_PASSWORD_HASH = get_password_hash("timing-equaliser-not-a-real-password")


def burn_password_check() -> None:
    """Spend the same CPU time as a real password check (user-enumeration defence)."""
    verify_password("invalid", _DUMMY_PASSWORD_HASH)


def _dt_to_us(dt: datetime) -> int:
    """Convert a datetime to exact integer microseconds since epoch."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.replace(microsecond=0).timestamp()) * 1_000_000 + dt.microsecond


def create_access_token(
    data: dict[str, Any],
    expires_delta: Optional[timedelta] = None,
    not_before_us: Optional[int] = None,
) -> str:
    """Encode a signed JWT access token with expiry and issued-at claims."""
    now = datetime.now(timezone.utc)
    now_us = _dt_to_us(now)
    if not_before_us is not None and now_us < not_before_us:
        now_us = not_before_us
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {**data, "exp": expire, "iat": now, "iat_us": now_us}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Decode and validate the bearer token and return the authenticated, active user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        user_id = uuid.UUID(str(payload["sub"]))
        tenant_id = uuid.UUID(str(payload["tenant_id"]))
        issued_at = int(payload.get("iat", 0))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise credentials_exception from None

    result = await db.execute(
        select(User, Tenant.is_active)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(User.id == user_id, User.tenant_id == tenant_id)
    )
    row = result.one_or_none()
    if row is None:
        raise credentials_exception
    user, tenant_is_active = row
    # A password change/reset signs out every token issued before (or in the same microsecond as) it.
    if user.password_changed_at is not None:
        changed = user.password_changed_at
        if changed.tzinfo is None:
            changed = changed.replace(tzinfo=timezone.utc)
        changed_us = _dt_to_us(changed)
        if "iat_us" in payload:
            try:
                if int(payload["iat_us"]) <= changed_us:
                    raise credentials_exception
            except (TypeError, ValueError):
                raise credentials_exception from None
        elif issued_at <= int(changed.timestamp()):
            raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user account")
    if not tenant_is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization account is inactive")

    set_current_tenant_id(user.tenant_id)
    return user


async def require_admin(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    """Enforce the Administrator role."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required")
    return current_user


async def require_reviewer_or_admin(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    """Enforce the Reviewer or Administrator role (Viewers are read-only)."""
    if current_user.role not in (UserRole.ADMIN, UserRole.REVIEWER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reviewer or Administrator privileges required",
        )
    return current_user
