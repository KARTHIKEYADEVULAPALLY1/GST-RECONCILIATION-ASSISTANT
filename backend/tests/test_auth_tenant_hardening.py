"""Tests for audit findings #8 & #9: auth edge cases, proxy IP, rate limiting, and tenant isolation."""

from starlette.requests import Request

from app.config import settings
from app.models.auth_token import PURPOSE_PASSWORD_RESET, PURPOSE_VERIFY_EMAIL
from app.models.user import UserRole
from app.services import email as email_service
from app.services.account_tokens import issue_token
from app.services.audit_service import client_ip
from app.services.login_throttle import LoginThrottle, login_throttle
from tests.conftest import add_user, create_tenant_with_user, login, new_client


def _make_request(peer_host: str | None, headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/auth/login",
        "headers": headers or [],
        "query_string": b"",
        "client": (peer_host, 12345) if peer_host is not None else None,
    }
    return Request(scope)


def test_client_ip_handles_trusted_proxies_and_rejects_untrusted_spoofing():
    # Trusted Render CGNAT proxy with spoofed leftmost IP -> picks rightmost untrusted IP
    req_render = _make_request(
        "100.64.5.10",
        [(b"x-forwarded-for", b"1.2.3.4, 203.0.113.77, 10.10.1.5")],
    )
    assert client_ip(req_render) == "203.0.113.77"

    # Untrusted direct client trying to spoof X-Forwarded-For -> XFF ignored completely
    req_spoof = _make_request(
        "198.51.100.42",
        [(b"x-forwarded-for", b"127.0.0.1, 10.0.0.1")],
    )
    assert client_ip(req_spoof) == "198.51.100.42"

    # Non-IP header garbage skipped cleanly when behind trusted proxy
    req_garbage = _make_request(
        "127.0.0.1",
        [(b"x-forwarded-for", b"not-an-ip, 192.0.2.88")],
    )
    assert client_ip(req_garbage) == "192.0.2.88"


def test_login_throttle_does_not_leak_buckets_and_preserves_lockouts_on_eviction(monkeypatch):
    import app.services.login_throttle as lt_mod

    throttle = LoginThrottle(max_attempts=2, window_seconds=60)
    # Clean retry_after checks must not allocate entries in _failures
    for i in range(100):
        assert throttle.retry_after("10.0.0.1", f"clean{i}@firm.in") == 0
    assert len(throttle._failures) == 0

    monkeypatch.setattr(lt_mod, "_MAX_TRACKED_KEYS", 5)
    for i in range(4):
        throttle.record_failure(f"192.0.2.{i}", f"old{i}@firm.in")
    # Active attacker should still be locked out after overflow eviction drops older buckets
    throttle.record_failure("203.0.113.99", "target@firm.in")
    throttle.record_failure("203.0.113.99", "target@firm.in")
    assert throttle.retry_after("203.0.113.99", "target@firm.in") > 0


async def test_inactive_user_and_inactive_tenant_auth_and_token_protections(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILED_ATTEMPTS", 3)
    monkeypatch.setattr(login_throttle, "max_attempts", 3)

    t_active, admin = await create_tenant_with_user(db_session, tenant_name="Active Firm", email="admin@active.in")
    inactive_u = await add_user(db_session, t_active.id, email="disabled@active.in", password="UserPass123!")
    reset_tok = await issue_token(db_session, inactive_u, PURPOSE_PASSWORD_RESET, "127.0.0.1")
    inactive_u.is_active = False
    await db_session.commit()

    # Inactive user cannot redeem reset token or log in, and repeated failures trigger 429 throttle
    assert (
        await client.post("/api/auth/reset-password", json={"token": reset_tok, "new_password": "NewUserPass456!"})
    ).status_code == 400
    assert (await client.post("/api/auth/login", json={"email": "disabled@active.in", "password": "UserPass123!"})).status_code == 403
    assert (await client.post("/api/auth/token", data={"username": "disabled@active.in", "password": "UserPass123!"})).status_code == 403
    assert (await client.post("/api/auth/login", json={"email": "disabled@active.in", "password": "UserPass123!"})).status_code == 403
    throttled = await client.post("/api/auth/login", json={"email": "disabled@active.in", "password": "UserPass123!"})
    assert throttled.status_code == 429

    # Inactive tenant blocks login, forgot-password emails, and verify/reset token redemption
    t_off, off_user = await create_tenant_with_user(db_session, tenant_name="Suspended Firm", email="owner@suspended.in")
    off_tok = await issue_token(db_session, off_user, PURPOSE_VERIFY_EMAIL, "127.0.0.1")
    off_reset = await issue_token(db_session, off_user, PURPOSE_PASSWORD_RESET, "127.0.0.1")
    t_off.is_active = False
    await db_session.commit()

    assert (await client.post("/api/auth/login", json={"email": "owner@suspended.in", "password": "AdminPass123!"})).status_code == 401
    assert (await client.post("/api/auth/verify-email", json={"token": off_tok})).status_code == 400
    assert (
        await client.post("/api/auth/reset-password", json={"token": off_reset, "new_password": "BrandNewPassword123!"})
    ).status_code == 400
    email_service.outbox.clear()
    await client.post("/api/auth/forgot-password", json={"email": "owner@suspended.in"})
    assert email_service.outbox == []

    # Active admin still unaffected
    admin_h = await login(client, "admin@active.in", "AdminPass123!")
    assert (await client.get("/api/auth/me", headers=admin_h)).status_code == 200


async def test_multitenant_same_email_with_distinct_passwords_and_inactive_tenant(client, db_session):
    t1, _ = await create_tenant_with_user(db_session, tenant_name="Firm Alpha", email="a@alpha.in")
    t2, _ = await create_tenant_with_user(db_session, tenant_name="Firm Beta", email="b@beta.in")

    await add_user(db_session, t1.id, email="shared@ca.in", password="AlphaPassword1!")
    await add_user(db_session, t2.id, email="shared@ca.in", password="BetaPassword2!")

    h_alpha = await login(client, "shared@ca.in", "AlphaPassword1!")
    h_beta = await login(client, "shared@ca.in", "BetaPassword2!")
    assert (await client.get("/api/auth/me", headers=h_alpha)).json()["tenant_id"] == str(t1.id)
    assert (await client.get("/api/auth/me", headers=h_beta)).json()["tenant_id"] == str(t2.id)

    # Suspending Firm Alpha leaves Firm Beta login and session intact
    t1.is_active = False
    await db_session.commit()
    assert (await client.get("/api/auth/me", headers=h_alpha)).status_code == 403
    assert (await client.get("/api/auth/me", headers=h_beta)).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": "shared@ca.in", "password": "AlphaPassword1!"})).status_code == 401
    h_beta2 = await login(client, "shared@ca.in", "BetaPassword2!")
    assert (await client.get("/api/auth/me", headers=h_beta2)).json()["tenant_id"] == str(t2.id)


async def test_comprehensive_cross_tenant_isolation_across_all_endpoints(client, db_session):
    t_a, admin_a = await create_tenant_with_user(db_session, tenant_name="Tenant A", email="admin@ta.in")
    rev_a = await add_user(db_session, t_a.id, email="rev@ta.in", role=UserRole.REVIEWER)
    rev_a.is_active = False
    await db_session.commit()

    _, _ = await create_tenant_with_user(db_session, tenant_name="Tenant B", email="admin@tb.in")
    h_a = await login(client, "admin@ta.in", "AdminPass123!")
    h_b = await login(client, "admin@tb.in", "AdminPass123!")

    cid_a = await new_client(client, h_a, "Client Alpha", "27ABCDE1234F1Z5")
    sid_a = (
        await client.post(
            "/api/reconciliations/sessions",
            json={"client_id": cid_a, "period_month": 4, "period_year": 2024, "name": "TA Apr 2024"},
            headers=h_a,
        )
    ).json()["id"]

    pr_csv = b"Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n27ABCDE1234F1Z5,INV-1,15/04/2024,1000,180,0,0,0"
    g2b_csv = b"Supplier GSTIN,Invoice Number,Invoice Date,Taxable Value,IGST,CGST,SGST,Cess\n27ABCDE1234F1Z5,INV-2,15/04/2024,1000,180,0,0,0"
    assert (await client.post(f"/api/reconciliations/sessions/{sid_a}/upload/pr", files={"file": ("pr.csv", pr_csv, "text/csv")}, headers=h_a)).status_code == 200
    up_2b = await client.post(f"/api/reconciliations/sessions/{sid_a}/upload/gstr2b", files={"file": ("2b.csv", g2b_csv, "text/csv")}, headers=h_a)
    assert up_2b.status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid_a}/run-matching", headers=h_a)).status_code == 200

    results_a = (await client.get(f"/api/reconciliations/sessions/{sid_a}/results", headers=h_a)).json()["items"]
    match_a = results_a[0]
    g2b_id_a = (await client.get(f"/api/ims/sessions/{sid_a}", headers=h_a)).json()["items"][0]["gstr2b_record_id"]

    # Every Tenant A resource must return 404 when requested by Tenant B Admin
    cross_tenant_checks = [
        ("GET", f"/api/clients/{cid_a}", None),
        ("PATCH", f"/api/clients/{cid_a}", {"name": "Hijacked"}),
        ("DELETE", f"/api/clients/{cid_a}", None),
        ("PATCH", f"/api/tenants/me/users/{rev_a.id}", {"role": "admin"}),
        ("GET", f"/api/review/sessions/{sid_a}/summary", None),
        ("GET", f"/api/review/sessions/{sid_a}/suggestions", None),
        ("PATCH", f"/api/review/matches/{match_a['id']}/reject", {}),
        ("PATCH", f"/api/review/matches/{match_a['id']}/reset", None),
        ("GET", f"/api/reports/sessions/{sid_a}/supplier-followups", None),
        ("GET", f"/api/reports/sessions/{sid_a}/supplier-followups/download", None),
        ("GET", f"/api/ims/sessions/{sid_a}", None),
        ("PATCH", f"/api/ims/records/{g2b_id_a}", {"action": "accept"}),
        ("GET", f"/api/ims/sessions/{sid_a}/download", None),
        ("PATCH", f"/api/retention/clients/{cid_a}", {"retention_months": 96}),
        ("POST", f"/api/retention/sessions/{sid_a}/hold", {"reason": "Attempted cross-tenant hold"}),
        ("POST", f"/api/retention/users/{rev_a.id}/anonymise", {"reason": "Attempted cross-tenant erase"}),
        ("POST", "/api/retention/delete", {"session_ids": [sid_a], "reason": "Attempted cross-tenant delete"}),
        ("POST", f"/api/reconciliations/sessions/{sid_a}/run-matching", None),
        ("DELETE", f"/api/reconciliations/sessions/{sid_a}", None),
    ]
    for method, url, payload in cross_tenant_checks:
        res = await client.request(method, url, json=payload, headers=h_b)
        assert res.status_code == 404, f"{method} {url} returned {res.status_code}: {res.text}"

    # Tenant B cannot upload files into Tenant A's session
    cross_upload = await client.post(
        f"/api/reconciliations/sessions/{sid_a}/upload/pr",
        files={"file": ("pr.csv", pr_csv, "text/csv")},
        headers=h_b,
    )
    assert cross_upload.status_code == 404

    # Tenant B's audit trail, clients list, and retention overview remain strictly scoped to Tenant B
    assert (await client.get("/api/clients", headers=h_b)).json() == []
    assert (await client.get("/api/audit/logs", headers=h_b)).json()["items"] == []
    assert [u["email"] for u in (await client.get("/api/tenants/me/users", headers=h_b)).json()] == ["admin@tb.in"]


def test_multiworker_rate_limit_startup_advisory(monkeypatch, caplog):
    from app.main import create_app

    monkeypatch.setenv("UVICORN_WORKERS", "2")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SECRET_KEY", "z" * 40)
    monkeypatch.setattr(settings, "BCRYPT_ROUNDS", 12)
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", ["https://gst-reconciliation-assistant.vercel.app"])
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql://u:p@ep-x-pooler.aws.neon.tech/db?sslmode=require")

    with caplog.at_level("WARNING", logger="app"):
        create_app()
    assert any("UVICORN_WORKERS=2" in rec.message for rec in caplog.records)
