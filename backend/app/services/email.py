"""Outgoing email with three interchangeable backends.

* ``smtp``    – any SMTP provider (Gmail/Workspace, Zoho Mail, Amazon SES, Brevo, ...).
* ``console`` – writes the message to the backend log (default when SMTP is not configured,
  so password-reset links can be tested locally without an email account).
* ``memory``  – keeps messages in ``outbox`` (automated tests).

Sending never raises into the request: failures are logged, and the API answers the same way
whether or not delivery succeeded (so responses can't be used to probe accounts).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import logging
import smtplib
import ssl

from app.config import settings

logger = logging.getLogger("app.email")


@dataclass
class SentEmail:
    to: str
    subject: str
    body: str


outbox: list[SentEmail] = []


def _build(to: str, subject: str, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=(settings.EMAIL_FROM.rsplit("@", 1)[-1].rstrip(">") or "localhost"))
    msg.set_content(body)
    return msg


def _send_smtp(msg: EmailMessage) -> None:
    host, port = settings.SMTP_HOST, settings.SMTP_PORT
    context = ssl.create_default_context()
    if settings.SMTP_SECURITY == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    try:
        if settings.SMTP_SECURITY == "starttls":
            server.starttls(context=context)
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass


async def send_email(to: str, subject: str, body: str) -> bool:
    """Send one plain-text email. Returns True when handed to the backend successfully."""
    backend = settings.email_backend
    try:
        if backend == "memory":
            outbox.append(SentEmail(to=to, subject=subject, body=body))
        elif backend == "console":
            logger.info("EMAIL (console backend, not sent)\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        else:
            await asyncio.to_thread(_send_smtp, _build(to, subject, body))
        return True
    except Exception:  # pragma: no cover - depends on the provider
        logger.exception("Failed to send email to %s (subject %r)", to, subject)
        return False
