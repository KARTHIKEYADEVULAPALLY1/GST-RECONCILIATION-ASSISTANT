"""Security tests: production config guards, RBAC, tenant isolation, login throttling, headers."""

import pytest

from app.config import InsecureConfigurationError, Settings, settings
from app.models.user import UserRole
from tests.conftest import add_user, create_tenant_with_user, first_client_id, login, make_excel_bytes, new_client

GOOD_PROD = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": "x" * 48,
    "DATABASE_URL": "postgresql+asyncpg://gst_user:S3cure-Pass@db:5432/gst",
    "ALLOWED_ORIGINS": "https://gst.example.com",
    "DEBUG": False,
    "BCRYPT_ROUNDS": 12,
}


# ─── Configuration guards ───────────────────────────────────────────────────────────────

def test_production_refuses_default_secrets():
    with pytest.raises(InsecureConfigurationError) as exc:
        Settings(_env_file=None, ENVIRONMENT="production", BCRYPT_ROUNDS=12)
    message = str(exc.value)
    assert "SECRET_KEY" in message
    assert "default development password" in message


@pytest.mark.parametrize(
    "override, expected",
    [
        ({"SECRET_KEY": "short"}, "at least 32"),
        ({"DEBUG": True}, "DEBUG"),
        ({"ALLOWED_ORIGINS": "*"}, "'*'"),
        ({"DATABASE_URL": "sqlite+aiosqlite:///x.db"}, "PostgreSQL"),
        ({"BCRYPT_ROUNDS": 4}, "BCRYPT_ROUNDS"),
    ],
)
def test_production_guard_individual_checks(override, expected):
    with pytest.raises(InsecureConfigurationError, match=expected):
        Settings(_env_file=None, **{**GOOD_PROD, **override})


def test_production_accepts_safe_settings_and_disables_docs():
    cfg = Settings(_env_file=None, **GOOD_PROD)
    assert cfg.is_production
    assert cfg.api_docs_enabled is False
    assert cfg.ALLOWED_ORIGINS == ["https://gst.example.com"]


def test_allowed_origins_accepts_json_or_csv():
    assert Settings(_env_file=None, ALLOWED_ORIGINS='["http://a", "http://b"]').ALLOWED_ORIGINS == ["http://a", "http://b"]
    assert Settings(_env_file=None, ALLOWED_ORIGINS="http://a, http://b").ALLOWED_ORIGINS == ["http://a", "http://b"]


# ─── HTTP-level protections ─────────────────────────────────────────────────────────────

async def test_security_headers_present(client):
    res = await client.get("/api/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"


async def test_tenant_self_registration_disabled_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_TENANT_SELF_REGISTRATION", False)
    res = await client.post("/api/tenants/", json={"name": "Rogue Firm"})
    assert res.status_code == 403


async def test_login_errors_are_generic_and_throttled(client, db_session):
    await create_tenant_with_user(db_session, email="admin@a.com")
    unknown = await client.post("/api/auth/login", json={"email": "nobody@a.com", "password": "x"})
    wrong = await client.post("/api/auth/login", json={"email": "admin@a.com", "password": "wrong"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]

    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
        await client.post("/api/auth/token", data={"username": "admin@a.com", "password": "nope"})
    blocked = await client.post("/api/auth/login", json={"email": "admin@a.com", "password": "AdminPass123!"})
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


async def test_oauth2_form_login_works(client, db_session):
    await create_tenant_with_user(db_session, email="admin@a.com")
    res = await client.post("/api/auth/token", data={"username": "ADMIN@a.com", "password": "AdminPass123!"})
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "admin"


async def test_tampered_token_rejected(client, db_session):
    await create_tenant_with_user(db_session, email="admin@a.com")
    headers = await login(client, "admin@a.com", "AdminPass123!")
    token = headers["Authorization"].split()[1]
    bad = {"Authorization": f"Bearer {token[:-2]}xx"}
    assert (await client.get("/api/auth/me", headers=bad)).status_code == 401


async def test_inactive_user_cannot_use_token(client, db_session):
    tenant, admin = await create_tenant_with_user(db_session, email="admin@a.com")
    reviewer = await add_user(db_session, tenant.id, email="rev@a.com")
    admin_h = await login(client, "admin@a.com", "AdminPass123!")
    rev_h = await login(client, "rev@a.com", "Password123!")

    res = await client.patch(f"/api/tenants/me/users/{reviewer.id}", json={"is_active": False}, headers=admin_h)
    assert res.status_code == 200
    assert (await client.get("/api/auth/me", headers=rev_h)).status_code == 403


async def test_admin_cannot_demote_or_deactivate_self(client, db_session):
    _, admin = await create_tenant_with_user(db_session, email="admin@a.com")
    h = await login(client, "admin@a.com", "AdminPass123!")
    assert (await client.patch(f"/api/tenants/me/users/{admin.id}", json={"role": "viewer"}, headers=h)).status_code == 400
    assert (await client.patch(f"/api/tenants/me/users/{admin.id}", json={"is_active": False}, headers=h)).status_code == 400


# ─── RBAC ───────────────────────────────────────────────────────────────────────────────

async def _session_with_data(client, headers) -> str:
    res = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": await new_client(client, headers), "period_month": 4, "period_year": 2024, "name": "Apr 24"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    sid = res.json()["id"]
    pr = make_excel_bytes(["GSTIN", "Invoice No", "Taxable Value", "IGST"], [["27AAPFU0939F1ZV", "A-1", 100, 18]])
    gstr = make_excel_bytes(["GSTIN of supplier", "Invoice number", "Taxable Value", "Integrated Tax"], [["27AAPFU0939F1ZV", "A-1", 100, 18]])
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files={"file": ("pr.xlsx", pr)}, headers=headers)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/gstr2b", files={"file": ("2b.xlsx", gstr)}, headers=headers)).status_code == 200
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=headers)).status_code == 200
    return sid


async def test_viewer_is_read_only(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@a.com")
    await add_user(db_session, tenant.id, email="viewer@a.com", role=UserRole.VIEWER)
    admin_h = await login(client, "admin@a.com", "AdminPass123!")
    viewer_h = await login(client, "viewer@a.com", "Password123!")
    sid = await _session_with_data(client, admin_h)
    match_id = (await client.get(f"/api/reconciliations/sessions/{sid}/results", headers=admin_h)).json()["items"][0]["id"]

    # Reads allowed
    assert (await client.get(f"/api/reconciliations/sessions/{sid}/summary", headers=viewer_h)).status_code == 200
    assert (await client.get(f"/api/reconciliations/sessions/{sid}/results", headers=viewer_h)).status_code == 200
    assert (await client.get(f"/api/audit/sessions/{sid}/logs", headers=viewer_h)).status_code == 200
    assert (await client.get(f"/api/reports/sessions/{sid}/download", headers=viewer_h)).status_code == 200

    # Writes forbidden
    file = {"file": ("pr.xlsx", make_excel_bytes(["GSTIN"], []))}
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/upload/pr", files=file, headers=viewer_h)).status_code == 403
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/run-matching", headers=viewer_h)).status_code == 403
    assert (await client.patch(f"/api/review/matches/{match_id}/accept", json={}, headers=viewer_h)).status_code == 403
    assert (await client.post("/api/reconciliations/sessions", json={"client_id": await first_client_id(client, admin_h), "period_month": 5, "period_year": 2024, "name": "x"}, headers=viewer_h)).status_code == 403
    assert (await client.get("/api/audit/logs", headers=viewer_h)).status_code == 403
    assert (await client.get("/api/tenants/me/users", headers=viewer_h)).status_code == 403


async def test_reviewer_cannot_manage_users_or_reopen(client, db_session):
    tenant, _ = await create_tenant_with_user(db_session, email="admin@a.com")
    await add_user(db_session, tenant.id, email="rev@a.com", role=UserRole.REVIEWER)
    rev_h = await login(client, "rev@a.com", "Password123!")
    sid = await _session_with_data(client, rev_h)
    assert (await client.post("/api/tenants/me/users", json={"email": "x@a.com", "password": "Password123!", "full_name": "X Y"}, headers=rev_h)).status_code == 403
    assert (await client.post(f"/api/reconciliations/sessions/{sid}/reopen", headers=rev_h)).status_code == 403
    assert (await client.delete(f"/api/reconciliations/sessions/{sid}", headers=rev_h)).status_code == 403


# ─── Tenant isolation ───────────────────────────────────────────────────────────────────

async def test_cross_tenant_access_is_not_found(client, db_session):
    await create_tenant_with_user(db_session, tenant_name="Firm A", email="a@a.com")
    await create_tenant_with_user(db_session, tenant_name="Firm B", email="b@b.com")
    a_h = await login(client, "a@a.com", "AdminPass123!")
    b_h = await login(client, "b@b.com", "AdminPass123!")
    sid = await _session_with_data(client, a_h)
    results = (await client.get(f"/api/reconciliations/sessions/{sid}/results", headers=a_h)).json()["items"]
    match = results[0]

    for url in (
        f"/api/reconciliations/sessions/{sid}",
        f"/api/reconciliations/sessions/{sid}/results",
        f"/api/reconciliations/sessions/{sid}/summary",
        f"/api/reconciliations/sessions/{sid}/validation-preview",
        f"/api/reports/sessions/{sid}/download",
    ):
        assert (await client.get(url, headers=b_h)).status_code == 404, url

    assert (await client.patch(f"/api/review/matches/{match['id']}/accept", json={}, headers=b_h)).status_code == 404
    link = {"pr_record_id": match["pr_record"]["id"], "gstr2b_record_id": match["gstr2b_record"]["id"]}
    assert (await client.post("/api/review/matches/manual-link", json=link, headers=b_h)).status_code == 404
    assert (await client.get(f"/api/audit/sessions/{sid}/logs", headers=b_h)).json()["total"] == 0
    assert (await client.get("/api/reconciliations/sessions", headers=b_h)).json()["total"] == 0

    # Same period is allowed for a different tenant
    res = await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": await new_client(client, b_h), "period_month": 4, "period_year": 2024, "name": "B"},
        headers=b_h,
    )
    assert res.status_code == 201
