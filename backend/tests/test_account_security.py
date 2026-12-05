"""Password reset by email, email verification, sign-out of other sessions, and SMTP delivery."""

from datetime import datetime, timedelta, timezone
import re
import socket

import jwt
import pytest
from sqlalchemy import select, update

from app.config import APP_VERSION, settings
from app.models.auth_token import AuthToken
from app.models.user import User, UserRole
from app.services import email as email_service
from tests.conftest import add_user, create_tenant_with_user, login

TOKEN_RE = re.compile(r"token=([A-Za-z0-9_\-]+)")
FORGOT_REPLY = "If an account exists for this email"


def _token_from_last_email(to: str) -> str:
    mail = [m for m in email_service.outbox if m.to == to][-1]
    return TOKEN_RE.search(mail.body).group(1)


def _old_token(user: User, seconds_ago: int = 30) -> dict[str, str]:
    """A token issued before a password change (iat in the past)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id), "tenant_id": str(user.tenant_id), "role": user.role.value,
        "iat": now - timedelta(seconds=seconds_ago), "exp": now + timedelta(hours=1),
    }
    return {"Authorization": f"Bearer {jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)}"}


async def test_forgot_password_never_reveals_accounts(client, db_session):
    await create_tenant_with_user(db_session, email="admin@a.in")
    unknown = await client.post("/api/auth/forgot-password", json={"email": "nobody@a.in"})
    known = await client.post("/api/auth/forgot-password", json={"email": "ADMIN@a.in"})
    assert unknown.status_code == known.status_code == 200
    assert unknown.json() == known.json() and FORGOT_REPLY in known.json()["message"]
    assert [m.to for m in email_service.outbox] == ["admin@a.in"]


async def test_reset_flow_single_use_and_signs_out_other_sessions(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_URL", "https://gst.example.com/")
    _, user = await create_tenant_with_user(db_session, email="admin@a.in")
    stale = _old_token(user)
    assert (await client.get("/api/auth/me", headers=stale)).status_code == 200

    await client.post("/api/auth/forgot-password", json={"email": "admin@a.in"})
    mail = email_service.outbox[-1]
    assert "https://gst.example.com/reset-password?token=" in mail.body and "60 minutes" in mail.body
    token = _token_from_last_email("admin@a.in")

    res = await client.post("/api/auth/reset-password", json={"token": token, "new_password": "BrandNew#2026"})
    assert res.status_code == 200
    new_h = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert (await client.get("/api/auth/me", headers=new_h)).json()["email_verified"] is True

    assert (await client.get("/api/auth/me", headers=stale)).status_code == 401  # other sessions signed out
    assert (await client.post("/api/auth/login", json={"email": "admin@a.in", "password": "AdminPass123!"})).status_code == 401
    assert (await client.post("/api/auth/login", json={"email": "admin@a.in", "password": "BrandNew#2026"})).status_code == 200
    again = await client.post("/api/auth/reset-password", json={"token": token, "new_password": "Another#2026"})
    assert again.status_code == 400 and "invalid or has expired" in again.json()["detail"]


async def test_reset_token_expiry_and_replacement(client, db_session):
    await create_tenant_with_user(db_session, email="admin@a.in")
    await client.post("/api/auth/forgot-password", json={"email": "admin@a.in"})
    first = _token_from_last_email("admin@a.in")
    await client.post("/api/auth/forgot-password", json={"email": "admin@a.in"})
    second = _token_from_last_email("admin@a.in")
    # A newer link replaces the older one.
    assert (await client.post("/api/auth/reset-password", json={"token": first, "new_password": "BrandNew#2026"})).status_code == 400

    await db_session.execute(update(AuthToken).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    await db_session.commit()
    assert (await client.post("/api/auth/reset-password", json={"token": second, "new_password": "BrandNew#2026"})).status_code == 400
    # Only hashes are stored.
    stored = (await db_session.execute(select(AuthToken.token_hash))).scalars().all()
    assert second not in stored and all(len(h) == 64 for h in stored)


async def test_reset_throttle_inactive_users_and_multiple_firms(client, db_session):
    t1, _ = await create_tenant_with_user(db_session, tenant_name="Firm A", email="shared@x.in")
    await create_tenant_with_user(db_session, tenant_name="Firm B", email="shared@x.in")
    gone = await add_user(db_session, t1.id, email="gone@x.in")
    gone.is_active = False
    await db_session.commit()

    await client.post("/api/auth/forgot-password", json={"email": "shared@x.in"})
    assert len([m for m in email_service.outbox if m.to == "shared@x.in"]) == 2  # one link per firm
    await client.post("/api/auth/forgot-password", json={"email": "gone@x.in"})
    assert not any(m.to == "gone@x.in" for m in email_service.outbox)

    for _ in range(settings.PASSWORD_RESET_MAX_PER_HOUR - 1):
        await client.post("/api/auth/forgot-password", json={"email": "shared@x.in"})
    assert (await client.post("/api/auth/forgot-password", json={"email": "shared@x.in"})).status_code == 429


async def test_change_password_rotates_token(client, db_session):
    _, user = await create_tenant_with_user(db_session, email="admin@a.in")
    stale = _old_token(user)
    h = await login(client, "admin@a.in", "AdminPass123!")
    res = await client.post(
        "/api/auth/change-password", json={"current_password": "AdminPass123!", "new_password": "Changed#2026"}, headers=h
    )
    assert res.status_code == 200 and res.json()["access_token"]
    fresh = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert (await client.get("/api/auth/me", headers=fresh)).status_code == 200
    assert (await client.get("/api/auth/me", headers=stale)).status_code == 401


async def test_signup_sends_verification_and_verify_flow(client, db_session):
    res = await client.post("/api/auth/register", json={
        "firm_name": "Rao & Co", "full_name": "Priya Rao", "email": "priya@rao.in", "password": "Str0ngPass!",
    })
    h = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert res.json()["user"]["email_verified"] is False
    mail = email_service.outbox[-1]
    assert mail.to == "priya@rao.in" and "verify-email?token=" in mail.body and "Rao & Co" in mail.body

    again = await client.post("/api/auth/resend-verification", headers=h)
    assert again.status_code == 200 and "priya@rao.in" in again.json()["message"]
    token = _token_from_last_email("priya@rao.in")
    ok = await client.post("/api/auth/verify-email", json={"token": token})
    assert ok.status_code == 200
    assert (await client.get("/api/auth/me", headers=h)).json()["email_verified"] is True
    assert (await client.post("/api/auth/verify-email", json={"token": token})).status_code == 400
    assert "already confirmed" in (await client.post("/api/auth/resend-verification", headers=h)).json()["message"]

    # Users added by an Admin are treated as verified.
    added = await client.post(
        "/api/tenants/me/users",
        json={"email": "staff@rao.in", "password": "TempPass123", "full_name": "Staff One", "role": UserRole.REVIEWER.value},
        headers=h,
    )
    staff_h = await login(client, "staff@rao.in", "TempPass123")
    assert added.status_code == 201
    assert (await client.get("/api/auth/me", headers=staff_h)).json()["email_verified"] is True


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_smtp_backend_delivers(monkeypatch):
    controller_mod = pytest.importorskip("aiosmtpd.controller")
    received: list = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            received.append(envelope)
            return "250 OK"

    port = _free_port()
    controller = controller_mod.Controller(Handler(), hostname="127.0.0.1", port=port)
    controller.start()
    try:
        monkeypatch.setattr(settings, "EMAIL_BACKEND", "smtp")
        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "SMTP_PORT", port)
        monkeypatch.setattr(settings, "SMTP_SECURITY", "none")
        monkeypatch.setattr(settings, "EMAIL_FROM", "GST Assistant <no-reply@example.com>")
        assert await email_service.send_email("ca@example.com", "Test subject", "Hello from the test")
    finally:
        controller.stop()
    assert len(received) == 1
    assert received[0].rcpt_tos == ["ca@example.com"]
    content = received[0].content.decode()
    assert "Subject: Test subject" in content and "Hello from the test" in content


def test_error_monitoring_off_without_dsn_and_private_when_on(monkeypatch):
    from app import main

    monkeypatch.setattr(settings, "SENTRY_DSN", None)
    assert main.init_error_monitoring() is False

    sentry_sdk = pytest.importorskip("sentry_sdk")
    captured: dict = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: captured.update(kw))
    monkeypatch.setattr(settings, "SENTRY_DSN", "https://key@o0.ingest.example.com/1")
    assert main.init_error_monitoring() is True
    assert captured["send_default_pii"] is False and captured["include_local_variables"] is False
    assert captured["max_request_body_size"] == "never" and captured["release"].endswith(APP_VERSION)


async def test_email_templates_multipart_and_escaping(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_URL", "https://gst-reconciliation-assistant.vercel.app")
    res = await client.post(
        "/api/auth/register",
        json={
            "firm_name": "Mehta & <Tax> LLP",
            "full_name": "Rohan <Admin>",
            "email": "rohan@mehta.in",
            "password": "Str0ngPass!",
        },
    )
    assert res.status_code == 201
    verify_mail = email_service.outbox[-1]
    assert verify_mail.html_body is not None
    assert "GST Reconciliation Assistant" in verify_mail.html_body
    assert "https://gst-reconciliation-assistant.vercel.app/verify-email?token=" in verify_mail.body
    assert "https://gst-reconciliation-assistant.vercel.app/verify-email?token=" in verify_mail.html_body
    assert "48 hours" in verify_mail.html_body and "48 hours" in verify_mail.body
    assert "Confirm Email Address" in verify_mail.html_body
    assert "Security notice" in verify_mail.html_body
    # User-supplied values must be HTML-escaped
    assert "&lt;Admin&gt;" in verify_mail.html_body
    assert "<Admin>" not in verify_mail.html_body

    await client.post("/api/auth/forgot-password", json={"email": "rohan@mehta.in"})
    reset_mail = email_service.outbox[-1]
    assert reset_mail.html_body is not None
    assert "https://gst-reconciliation-assistant.vercel.app/reset-password?token=" in reset_mail.html_body
    assert "60 minutes" in reset_mail.html_body and "60 minutes" in reset_mail.body
    assert "Reset Password" in reset_mail.html_body


async def test_resend_verification_rate_limit(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "firm_name": "Limit Firm",
            "full_name": "Neha Shah",
            "email": "neha@limit.in",
            "password": "Str0ngPass!",
        },
    )
    assert res.status_code == 201
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    for _ in range(settings.PASSWORD_RESET_MAX_PER_HOUR):
        ok = await client.post("/api/auth/resend-verification", headers=headers)
        assert ok.status_code == 200
    limited = await client.post("/api/auth/resend-verification", headers=headers)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


async def test_resend_https_api_driver_and_autodetect(monkeypatch):
    import httpx

    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["json"] = request.content.decode("utf-8")
        return httpx.Response(200, json={"id": "email_123"})

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", None)
    monkeypatch.setattr(settings, "EMAIL_BACKEND", None)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_secret_key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "GST Reconciliation Assistant <no-reply@example.com>")

    assert settings.email_provider == "resend"
    sent = await email_service.send_email(
        "ca@example.com",
        "Reset Password",
        "Plain body",
        html_body="<p>HTML body</p>",
    )
    assert sent is True
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["auth"] == "Bearer re_test_secret_key"
    assert '"html": "<p>HTML body</p>"' in captured["json"] or '"html":"<p>HTML body</p>"' in captured["json"]


async def test_resend_https_api_error_returns_false(monkeypatch):
    import httpx

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"message": "Invalid from address"})

    transport = httpx.MockTransport(fail_handler)
    real_async_client = httpx.AsyncClient

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "resend")
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_secret_key")

    assert await email_service.send_email("ca@example.com", "Test", "Plain") is False


async def test_console_fallback_and_production_startup_warning(monkeypatch, caplog):
    import logging

    monkeypatch.setattr(settings, "EMAIL_PROVIDER", None)
    monkeypatch.setattr(settings, "EMAIL_BACKEND", None)
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    monkeypatch.setattr(settings, "SMTP_HOST", None)

    assert settings.email_provider == "console"
    with caplog.at_level(logging.INFO, logger="app.email"):
        ok = await email_service.send_email("dev@example.com", "Verify", "Click https://app/verify-email?token=abc")
    assert ok is True
    assert any("EMAIL (console backend, not sent)" in rec.message and "token=abc" in rec.message for rec in caplog.records)

    caplog.clear()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with caplog.at_level(logging.WARNING, logger="app.email"):
        provider = email_service.log_email_configuration()
    assert provider == "console"
    assert any(rec.levelno == logging.WARNING and "console" in rec.message.lower() for rec in caplog.records)


async def test_smtp_multipart_and_timeout(monkeypatch):
    controller_mod = pytest.importorskip("aiosmtpd.controller")
    received: list = []

    class Handler:
        async def handle_DATA(self, server, session, envelope):
            received.append(envelope)
            return "250 OK"

    port = _free_port()
    controller = controller_mod.Controller(Handler(), hostname="127.0.0.1", port=port)
    controller.start()
    try:
        monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
        monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "SMTP_PORT", port)
        monkeypatch.setattr(settings, "SMTP_SECURITY", "none")
        monkeypatch.setattr(settings, "SMTP_TIMEOUT_SECONDS", 15)
        monkeypatch.setattr(settings, "EMAIL_FROM", "GST Assistant <no-reply@example.com>")
        ok = await email_service.send_email(
            "ca@example.com",
            "Multipart Test",
            "Plain text link",
            html_body="<html><body><a href='https://example.com'>Click</a></body></html>",
        )
        assert ok is True
    finally:
        controller.stop()
    content = received[0].content.decode()
    assert "Content-Type: text/plain" in content
    assert "Content-Type: text/html" in content
    assert "Plain text link" in content
    assert "https://example.com" in content


async def test_brevo_https_api_driver_autodetect_and_from_parsing(monkeypatch, caplog):
    import json
    import logging
    import httpx

    requests_seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(
            {
                "url": str(request.url),
                "api_key": request.headers.get("api-key"),
                "payload": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(201, json={"messageId": "<msg-1@brevo>"})

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", None)
    monkeypatch.setattr(settings, "EMAIL_BACKEND", None)
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-secret-brevo-key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "GST Reconciliation Assistant <no-reply@gst.example.com>")

    assert settings.email_provider == "brevo"

    with caplog.at_level(logging.INFO, logger="app.email"):
        provider = email_service.log_email_configuration()
    assert provider == "brevo"
    assert any("Email provider: brevo (HTTPS API, from=" in rec.message for rec in caplog.records)
    assert all("xkeysib-secret-brevo-key" not in rec.message for rec in caplog.records)

    # 1. Formatted "Name <email@domain.com>"
    ok = await email_service.send_email(
        "ca@example.com",
        "Verify Email",
        "Plain body",
        html_body="<p>HTML body</p>",
    )
    assert ok is True
    assert requests_seen[-1]["url"] == "https://api.brevo.com/v3/smtp/email"
    assert requests_seen[-1]["api_key"] == "xkeysib-secret-brevo-key"
    assert requests_seen[-1]["payload"] == {
        "sender": {"name": "GST Reconciliation Assistant", "email": "no-reply@gst.example.com"},
        "to": [{"email": "ca@example.com"}],
        "subject": "Verify Email",
        "textContent": "Plain body",
        "htmlContent": "<p>HTML body</p>",
    }

    # 2. Plain "email@domain.com"
    monkeypatch.setattr(settings, "EMAIL_FROM", "alerts@gst.example.com")
    ok2 = await email_service.send_email(
        "partner@example.com",
        "Reset Password",
        "Reset plain",
        html_body="<p>Reset HTML</p>",
    )
    assert ok2 is True
    assert requests_seen[-1]["payload"]["sender"] == {
        "name": settings.APP_NAME,
        "email": "alerts@gst.example.com",
    }


async def test_brevo_https_api_error_returns_false(monkeypatch):
    import httpx

    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"code": "unauthorized", "message": "Key not found"})

    transport = httpx.MockTransport(fail_handler)
    real_async_client = httpx.AsyncClient

    class PatchedAsyncClient(real_async_client):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = transport
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", PatchedAsyncClient)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-bad-key")

    assert await email_service.send_email("ca@example.com", "Test", "Plain", html_body="<p>HTML</p>") is False
