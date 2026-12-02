"""Sign-up (new firm + first Admin) and the public login-screen options."""

from app.config import Settings, settings
from tests.conftest import create_tenant_with_user, login, new_client

SIGNUP = {
    "firm_name": "Rao & Associates",
    "firm_gstin": "27aapfu0939f1zv",
    "full_name": "Priya Rao",
    "email": "Priya@RaoCA.in",
    "password": "Str0ngPass!",
}


async def test_register_creates_firm_and_admin_and_signs_in(client):
    res = await client.post("/api/auth/register", json=SIGNUP)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["user"]["role"] == "admin"
    assert body["user"]["email"] == "priya@raoca.in"
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    tenant = (await client.get("/api/tenants/me", headers=headers)).json()
    assert tenant["name"] == "Rao & Associates" and tenant["gstin"] == "27AAPFU0939F1ZV"
    # New firm starts empty and can sign in again with the same credentials.
    assert (await client.get("/api/reconciliations/sessions", headers=headers)).json()["total"] == 0
    assert (await client.post("/api/auth/login", json={"email": "priya@raoca.in", "password": "Str0ngPass!"})).status_code == 200
    # The admin can add staff to their own firm.
    staff = await client.post(
        "/api/tenants/me/users",
        json={"email": "staff@raoca.in", "password": "TempPass123", "full_name": "Staff One", "role": "reviewer"},
        headers=headers,
    )
    assert staff.status_code == 201
    logs = (await client.get("/api/audit/logs", headers=headers)).json()["items"]
    assert any(log["new_value"] and log["new_value"].get("via") == "self_registration" for log in logs)


async def test_register_rejects_existing_email_in_any_firm(client, db_session):
    await create_tenant_with_user(db_session, email="taken@firm.in")
    res = await client.post("/api/auth/register", json={**SIGNUP, "email": "TAKEN@firm.in"})
    assert res.status_code == 409
    assert "sign in" in res.json()["detail"].lower()


async def test_register_validation(client):
    assert (await client.post("/api/auth/register", json={**SIGNUP, "password": "short"})).status_code == 422
    assert (await client.post("/api/auth/register", json={**SIGNUP, "email": "not-an-email"})).status_code == 422
    assert (await client.post("/api/auth/register", json={**SIGNUP, "firm_gstin": "BADGSTIN"})).status_code == 400
    ok = await client.post("/api/auth/register", json={**SIGNUP, "firm_gstin": ""})
    assert ok.status_code == 201


async def test_register_disabled_and_options(client, monkeypatch):
    assert (await client.get("/api/auth/options")).json() == {"self_registration": True}
    monkeypatch.setattr(settings, "ALLOW_TENANT_SELF_REGISTRATION", False)
    assert (await client.get("/api/auth/options")).json() == {"self_registration": False}
    assert (await client.post("/api/auth/register", json=SIGNUP)).status_code == 403


async def test_register_is_throttled_per_ip(client):
    for i in range(settings.SIGNUP_MAX_PER_HOUR):
        await client.post("/api/auth/register", json={**SIGNUP, "email": f"user{i}@x.in"})
    res = await client.post("/api/auth/register", json={**SIGNUP, "email": "one-more@x.in"})
    assert res.status_code == 429


async def test_registered_firm_is_isolated(client, db_session):
    await create_tenant_with_user(db_session, tenant_name="Old Firm", email="a@old.in")
    old_h = await login(client, "a@old.in", "AdminPass123!")
    await client.post(
        "/api/reconciliations/sessions",
        json={"client_id": await new_client(client, old_h), "period_month": 4, "period_year": 2024, "name": "Old"},
        headers=old_h,
    )
    new = (await client.post("/api/auth/register", json=SIGNUP)).json()
    new_h = {"Authorization": f"Bearer {new['access_token']}"}
    assert (await client.get("/api/reconciliations/sessions", headers=new_h)).json()["total"] == 0
    assert len((await client.get("/api/tenants/me/users", headers=new_h)).json()) == 1


def test_self_registration_default_depends_on_environment():
    prod = dict(
        ENVIRONMENT="production", SECRET_KEY="x" * 48, BCRYPT_ROUNDS=12,
        DATABASE_URL="postgresql+asyncpg://u:S3cure@db/gst", ALLOWED_ORIGINS="https://gst.example.com",
    )
    assert Settings(_env_file=None, ENVIRONMENT="development").self_registration_enabled is True
    assert Settings(_env_file=None, **prod).self_registration_enabled is False
    assert Settings(_env_file=None, ALLOW_TENANT_SELF_REGISTRATION=True, **prod).self_registration_enabled is True
