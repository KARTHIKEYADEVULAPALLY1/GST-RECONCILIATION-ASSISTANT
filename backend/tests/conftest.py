"""Pytest fixtures: isolated async SQLite database per test and an HTTPX client against the app."""

import io
import os
from uuid import UUID

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("BCRYPT_ROUNDS", "4")  # fast hashing in tests only
os.environ.setdefault("EMAIL_BACKEND", "memory")  # capture emails instead of sending

import openpyxl
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.database import Base, get_db
from app.dependencies.auth import get_password_hash
from app.main import app
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.services import email as email_service
from app.services.login_throttle import login_throttle, reset_throttle, signup_throttle

AUDIT_IMMUTABILITY_RULES = (
    "CREATE OR REPLACE RULE audit_logs_no_update AS ON UPDATE TO audit_logs DO INSTEAD NOTHING",
    "CREATE OR REPLACE RULE audit_logs_no_delete AS ON DELETE TO audit_logs DO INSTEAD NOTHING",
)


@pytest.fixture(autouse=True)
def _test_settings(monkeypatch):
    """Tests that exercise onboarding rely on tenant self-registration; reset login throttling."""
    monkeypatch.setattr(settings, "ALLOW_TENANT_SELF_REGISTRATION", True)
    for throttle in (login_throttle, signup_throttle, reset_throttle):
        throttle.clear()
    email_service.outbox.clear()
    yield
    for throttle in (login_throttle, signup_throttle, reset_throttle):
        throttle.clear()


@pytest_asyncio.fixture(scope="function")
async def db_session(tmp_path):
    """Fresh schema per test: a per-test SQLite file by default, or the PostgreSQL database in
    ``TEST_DATABASE_URL`` (tables are created and dropped around each test)."""
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    engine = create_async_engine(url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        if "sqlite" not in url:
            # Same append-only rules as migration 0001, so PostgreSQL runs match production.
            for statement in AUDIT_IMMUTABILITY_RULES:
                await conn.execute(text(statement))

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session

    if "sqlite" not in url:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def client(db_session):
    """Async test client with the get_db dependency overridden."""

    async def _get_test_db():
        yield db_session

    app.dependency_overrides[get_db] = _get_test_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


# ─── Helpers shared by API tests ────────────────────────────────────────────────────────

def make_excel_bytes(headers: list, rows: list[list], sheet_title: str | None = None) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    if sheet_title:
        ws.title = sheet_title
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


async def create_tenant_with_user(
    db: AsyncSession,
    *,
    tenant_name: str = "Test CA Firm",
    email: str = "admin@test.com",
    password: str = "AdminPass123!",
    role: UserRole = UserRole.ADMIN,
) -> tuple[Tenant, User]:
    tenant = Tenant(name=tenant_name, is_active=True)
    db.add(tenant)
    await db.flush()
    user = await add_user(db, tenant.id, email=email, password=password, role=role)
    return tenant, user


async def add_user(
    db: AsyncSession,
    tenant_id: UUID,
    *,
    email: str,
    password: str = "Password123!",
    role: UserRole = UserRole.REVIEWER,
) -> User:
    user = User(
        tenant_id=tenant_id,
        email=email,
        hashed_password=get_password_hash(password),
        full_name=email.split("@")[0].title(),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    return user


async def login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    res = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def new_client(client: AsyncClient, headers: dict[str, str], name: str = "Acme Traders", gstin: str | None = None) -> str:
    """Create a client of the caller's firm via the API and return its id."""
    res = await client.post("/api/clients", json={"name": name, "gstin": gstin}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def first_client_id(client: AsyncClient, headers: dict[str, str]) -> str:
    res = await client.get("/api/clients", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()[0]["id"]
