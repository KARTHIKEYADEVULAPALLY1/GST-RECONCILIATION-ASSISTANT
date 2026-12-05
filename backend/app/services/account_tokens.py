"""Issue and redeem single-use email tokens (password reset, email verification) and render emails."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import html
import secrets
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.auth_token import PURPOSE_PASSWORD_RESET, AuthToken
from app.models.tenant import Tenant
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
    user = (
        await db.execute(
            select(User)
            .join(Tenant, Tenant.id == User.tenant_id)
            .where(User.id == token.user_id, User.is_active.is_(True), Tenant.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if user is None:
        return None
    token.used_at = now
    return user


def reset_link(raw: str) -> str:
    return f"{settings.app_base_url}/reset-password?token={raw}"


def verify_link(raw: str) -> str:
    return f"{settings.app_base_url}/verify-email?token={raw}"


def _render_email_html(
    *,
    heading: str,
    greeting_name: str,
    intro_html: str,
    action_label: str,
    action_url: str,
    expiry_notice: str,
    security_notice: str,
) -> str:
    """Render a clean, responsive inline-CSS HTML email branded for GST Reconciliation Assistant."""
    app_name = html.escape(settings.APP_NAME)
    safe_heading = html.escape(heading)
    safe_name = html.escape(greeting_name)
    safe_label = html.escape(action_label)
    safe_url = html.escape(action_url, quote=True)
    safe_expiry = html.escape(expiry_notice)
    safe_security = html.escape(security_notice)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_heading}</title>
</head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1e293b;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#f1f5f9;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:560px;background-color:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e2e8f0;box-shadow:0 4px 12px rgba(15,23,42,0.06);">
          <tr>
            <td style="background-color:#0f172a;padding:24px 32px;text-align:left;">
              <div style="font-size:18px;font-weight:700;color:#ffffff;letter-spacing:-0.01em;">
                {app_name}
              </div>
              <div style="font-size:11px;font-weight:600;color:#60a5fa;text-transform:uppercase;letter-spacing:0.08em;margin-top:4px;">
                Professional GST Reconciliation for CA Firms
              </div>
            </td>
          </tr>
          <tr>
            <td style="padding:32px;">
              <h1 style="margin:0 0 16px 0;font-size:20px;line-height:1.3;font-weight:700;color:#0f172a;">
                {safe_heading}
              </h1>
              <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#334155;">
                Hello {safe_name},
              </p>
              <p style="margin:0 0 24px 0;font-size:15px;line-height:1.6;color:#334155;">
                {intro_html}
              </p>
              <table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin:0 0 24px 0;">
                <tr>
                  <td style="border-radius:8px;background-color:#2563eb;">
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                       style="display:inline-block;padding:12px 24px;font-size:14px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:8px;">
                      {safe_label}
                    </a>
                  </td>
                </tr>
              </table>
              <div style="padding:14px 16px;background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;margin-bottom:20px;">
                <div style="font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;">
                  Button not working? Copy and paste this link into your browser:
                </div>
                <div style="font-size:12px;line-height:1.5;color:#2563eb;word-break:break-all;">
                  <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="color:#2563eb;text-decoration:underline;">{safe_url}</a>
                </div>
              </div>
              <p style="margin:0 0 12px 0;font-size:13px;line-height:1.5;color:#475569;">
                <strong>Expiry:</strong> {safe_expiry}
              </p>
              <p style="margin:0;font-size:13px;line-height:1.5;color:#64748b;">
                <strong>Security notice:</strong> {safe_security}
              </p>
            </td>
          </tr>
          <tr>
            <td style="background-color:#f8fafc;padding:18px 32px;border-top:1px solid #e2e8f0;font-size:12px;color:#64748b;line-height:1.5;">
              This is an automated security message from {app_name}. Please do not reply to this email.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def reset_email(user: User, firm: str, raw: str) -> tuple[str, str]:
    minutes = settings.PASSWORD_RESET_TOKEN_MINUTES
    url = reset_link(raw)
    return (
        f"Reset your {settings.APP_NAME} password",
        f"Hello {user.full_name},\n\n"
        f"We received a request to reset the password for {user.email} ({firm}).\n"
        f"Open this link within {minutes} minutes to choose a new password:\n\n"
        f"{url}\n\n"
        f"Expiry: This link expires in {minutes} minutes and can only be used once.\n"
        "Security notice: If you didn't request a password reset, you can safely ignore this email; "
        "your password will not change.\n",
    )


def reset_email_html(user: User, firm: str, raw: str) -> str:
    minutes = settings.PASSWORD_RESET_TOKEN_MINUTES
    url = reset_link(raw)
    return _render_email_html(
        heading="Reset your password",
        greeting_name=user.full_name,
        intro_html=(
            f"We received a request to reset the password for <strong>{html.escape(user.email)}</strong> "
            f"({html.escape(firm)})."
        ),
        action_label="Reset Password",
        action_url=url,
        expiry_notice=f"This link is valid for {minutes} minutes and can only be used once.",
        security_notice="If you didn't request a password reset, you can safely ignore this email — your password will not change.",
    )


def reset_email_bundle(user: User, firm: str, raw: str) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for a password-reset email."""
    subject, text_body = reset_email(user, firm, raw)
    return subject, text_body, reset_email_html(user, firm, raw)


def verify_email(user: User, firm: str, raw: str) -> tuple[str, str]:
    hours = settings.EMAIL_VERIFY_TOKEN_HOURS
    url = verify_link(raw)
    return (
        f"Confirm your email for {settings.APP_NAME}",
        f"Hello {user.full_name},\n\n"
        f"Please confirm that {user.email} is your email address for {firm}:\n\n"
        f"{url}\n\n"
        f"Expiry: This link is valid for {hours} hours and can only be used once.\n"
        "Security notice: If you didn't create this account, you can safely ignore this email.\n",
    )


def verify_email_html(user: User, firm: str, raw: str) -> str:
    hours = settings.EMAIL_VERIFY_TOKEN_HOURS
    url = verify_link(raw)
    return _render_email_html(
        heading="Confirm your email address",
        greeting_name=user.full_name,
        intro_html=(
            f"Please confirm that <strong>{html.escape(user.email)}</strong> is your work email address "
            f"for <strong>{html.escape(firm)}</strong>."
        ),
        action_label="Confirm Email Address",
        action_url=url,
        expiry_notice=f"This link is valid for {hours} hours and can only be used once.",
        security_notice="If you didn't create this account, you can safely ignore this email.",
    )


def verify_email_bundle(user: User, firm: str, raw: str) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for an email-verification message."""
    subject, text_body = verify_email(user, firm, raw)
    return subject, text_body, verify_email_html(user, firm, raw)
