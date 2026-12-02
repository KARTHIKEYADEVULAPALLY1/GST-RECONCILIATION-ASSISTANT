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
