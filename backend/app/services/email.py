"""Outgoing email with interchangeable delivery drivers.

* ``brevo``   – Brevo transactional HTTPS API (`https://api.brevo.com/v3/smtp/email`) over port 443
                via ``httpx.AsyncClient`` (recommended on cloud hosts like Render).
* ``resend``  – Resend HTTPS API (`https://api.resend.com/emails`) over port 443 via ``httpx.AsyncClient``.
* ``smtp``    – any SMTP provider (Gmail/Workspace, Zoho Mail, Amazon SES, Brevo, ...) supporting
                ``ssl`` (port 465), ``starttls`` (port 587), or ``none`` with explicit timeouts.
* ``console`` – writes the message to the backend log (default when neither ``BREVO_API_KEY``,
                ``RESEND_API_KEY``, nor ``SMTP_HOST`` is configured, handy in local development).
* ``memory``  – keeps messages in ``outbox`` (automated tests).

Sending never raises into the request: failures are logged, and the API answers the same way
whether or not delivery succeeded (so responses can't be used to probe accounts).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
import logging
import smtplib
import ssl
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger("app.email")


@dataclass
class SentEmail:
    to: str
    subject: str
    body: str
    html_body: str | None = None


outbox: list[SentEmail] = []


def _build(to: str, subject: str, body: str, html_body: str | None = None) -> EmailMessage:
    """Build a plain-text or multipart (text/plain + text/html) MIME email message."""
    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=(settings.EMAIL_FROM.rsplit("@", 1)[-1].rstrip(">") or "localhost"))
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    return msg


def _send_smtp(msg: EmailMessage) -> None:
    """Deliver a MIME email over SMTP with SSL or STARTTLS and bounded socket timeout."""
    if not settings.SMTP_HOST:
        raise ValueError("SMTP_HOST is not configured")
    host, port = settings.SMTP_HOST, settings.SMTP_PORT
    timeout = settings.SMTP_TIMEOUT_SECONDS
    context = ssl.create_default_context()
    if settings.SMTP_SECURITY == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
    try:
        if settings.SMTP_SECURITY == "starttls":
            server.starttls(context=context)
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except (smtplib.SMTPException, OSError):
            pass


def _parse_email_from(raw_from: str) -> tuple[str, str]:
    """Parse EMAIL_FROM supporting both 'Name <email@domain.com>' and plain 'email@domain.com'."""
    display_name, email_addr = parseaddr(raw_from)
    sender_email = email_addr.strip() or raw_from.strip()
    sender_name = display_name.strip() or settings.APP_NAME
    return sender_name, sender_email


async def _send_brevo(to: str, subject: str, body: str, html_body: str | None = None) -> None:
    """Deliver an email via the Brevo HTTPS API (port 443)."""
    if not settings.BREVO_API_KEY:
        raise ValueError("BREVO_API_KEY is not configured")
    sender_name, sender_email = _parse_email_from(settings.EMAIL_FROM)
    payload: dict[str, Any] = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": body,
    }
    if html_body:
        payload["htmlContent"] = html_body

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            settings.BREVO_API_URL,
            headers={
                "api-key": settings.BREVO_API_KEY,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
        )
    if response.status_code >= 400:
        logger.error("Brevo API delivery failed (HTTP %s): %s", response.status_code, response.text[:500])
        raise RuntimeError(f"Brevo API returned HTTP {response.status_code}")


async def _send_resend(to: str, subject: str, body: str, html_body: str | None = None) -> None:
    """Deliver an email via the Resend HTTPS API (port 443)."""
    if not settings.RESEND_API_KEY:
        raise ValueError("RESEND_API_KEY is not configured")
    payload: dict[str, Any] = {
        "from": settings.EMAIL_FROM,
        "to": [to],
        "subject": subject,
        "text": body,
    }
    if html_body:
        payload["html"] = html_body

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            settings.RESEND_API_URL,
            headers={
                "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
    if response.status_code >= 400:
        logger.error("Resend API delivery failed (HTTP %s): %s", response.status_code, response.text[:500])
        raise RuntimeError(f"Resend API returned HTTP {response.status_code}")


def log_email_configuration() -> str:
    """Log the active email provider at startup without exposing secrets; warn on console fallback in production."""
    provider = settings.email_provider
    if provider == "brevo":
        if not settings.BREVO_API_KEY:
            logger.warning("Email provider is 'brevo' but BREVO_API_KEY is missing; outgoing emails will fail.")
        else:
            logger.info("Email provider: brevo (HTTPS API, from=%s)", settings.EMAIL_FROM)
    elif provider == "resend":
        if not settings.RESEND_API_KEY:
            logger.warning("Email provider is 'resend' but RESEND_API_KEY is missing; outgoing emails will fail.")
        else:
            logger.info("Email provider: resend (HTTPS API, from=%s)", settings.EMAIL_FROM)
    elif provider == "smtp":
        if not settings.SMTP_HOST:
            logger.warning("Email provider is 'smtp' but SMTP_HOST is missing; outgoing emails will fail.")
        else:
            logger.info(
                "Email provider: smtp (host=%s, port=%s, security=%s, timeout=%ss, from=%s)",
                settings.SMTP_HOST,
                settings.SMTP_PORT,
                settings.SMTP_SECURITY,
                settings.SMTP_TIMEOUT_SECONDS,
                settings.EMAIL_FROM,
            )
    elif provider == "memory":
        logger.info("Email provider: memory (in-memory test outbox)")
    else:
        if settings.is_production:
            logger.warning(
                "Email provider is 'console' in production — password reset and verification emails will ONLY be logged, not delivered. Configure BREVO_API_KEY, RESEND_API_KEY, or SMTP_HOST."
            )
        else:
            logger.info("Email provider: console (emails will be logged, not sent)")
    return provider


async def send_email(to: str, subject: str, body: str, html_body: str | None = None) -> bool:
    """Send one transactional email (plain text + optional HTML). Returns True on handoff success."""
    provider = settings.email_provider
    try:
        if provider == "memory":
            outbox.append(SentEmail(to=to, subject=subject, body=body, html_body=html_body))
        elif provider == "console":
            logger.info("EMAIL (console backend, not sent)\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        elif provider == "brevo":
            await _send_brevo(to, subject, body, html_body=html_body)
        elif provider == "resend":
            await _send_resend(to, subject, body, html_body=html_body)
        else:
            await asyncio.to_thread(_send_smtp, _build(to, subject, body, html_body=html_body))
        return True
    except Exception:  # pragma: no cover - depends on the provider
        logger.exception("Failed to send email to %s via %s (subject %r)", to, provider, subject)
        return False
