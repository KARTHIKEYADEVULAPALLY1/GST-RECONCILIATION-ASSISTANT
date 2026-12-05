"""Create a tenant and its first users.

Usage (after ``alembic upgrade head``)::

    python scripts/seed.py                       # development: demo tenant + demo users
    SEED_TENANT_NAME="Sharma & Co" SEED_ADMIN_EMAIL=partner@sharma.in \\
        SEED_ADMIN_PASSWORD='...' python scripts/seed.py   # any environment

Behaviour
* Idempotent: existing tenants/users are left untouched (passwords are only changed with
  ``--reset-passwords``).
* Development (ENVIRONMENT != production) creates three demo users
  (admin@demo.com / admin123, reviewer@demo.com / reviewer123, viewer@demo.com / viewer123)
  unless SEED_ADMIN_EMAIL is set.
* Production never uses demo passwords: if SEED_ADMIN_PASSWORD is not provided a random
  password is generated and printed once.
"""

import argparse
from datetime import datetime, timezone
import asyncio
import os
import secrets
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.db_url import build_async_database_config  # noqa: E402
from app.dependencies.auth import get_password_hash  # noqa: E402
from app.models.client import Client  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEMO_CLIENTS = [
    ("Acme Traders", "27AAPFU0939F1ZV"),
    ("Beta Stores", None),
]

DEMO_USERS = [
    ("admin@demo.com", "admin123", "Demo Administrator", UserRole.ADMIN),
    ("reviewer@demo.com", "reviewer123", "Demo Reviewer", UserRole.REVIEWER),
    ("viewer@demo.com", "viewer123", "Demo Viewer", UserRole.VIEWER),
]


def _admin_password() -> tuple[str, bool]:
    """Return (password, was_generated). Operator-supplied passwords are never echoed."""
    supplied = os.environ.get("SEED_ADMIN_PASSWORD")
    return (supplied, False) if supplied else (secrets.token_urlsafe(16), True)


def planned_users() -> list[tuple[str, str, str, UserRole, bool]]:
    """(email, password, full name, role, show_password_in_output)."""
    admin_email = os.environ.get("SEED_ADMIN_EMAIL")
    if admin_email or settings.is_production:
        password, generated = _admin_password()
        email = (admin_email or "admin@example.com").strip().lower()
        name = os.environ.get("SEED_ADMIN_NAME", "Administrator")
        return [(email, password, name, UserRole.ADMIN, generated)]
    return [(*user, True) for user in DEMO_USERS]


async def seed(reset_passwords: bool) -> None:
    tenant_name = os.environ.get("SEED_TENANT_NAME", "Demo CA Firm")
    db_url, connect_args = build_async_database_config(settings.DATABASE_URL)
    engine = create_async_engine(db_url, echo=False, connect_args=connect_args)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as db:
        tenant = (await db.execute(select(Tenant).where(Tenant.name == tenant_name))).scalar_one_or_none()
        if tenant is None:
            tenant = Tenant(name=tenant_name, gstin=os.environ.get("SEED_TENANT_GSTIN") or None, is_active=True)
            db.add(tenant)
            await db.flush()
            print(f"[OK] Created tenant: {tenant_name} (ID: {tenant.id})")
        else:
            print(f"[INFO] Tenant already exists: {tenant.name} (ID: {tenant.id})")

        for email, password, full_name, role, show_password in planned_users():
            shown = password if show_password else "(password from SEED_ADMIN_PASSWORD)"
            user = (
                await db.execute(select(User).where(User.tenant_id == tenant.id, func.lower(User.email) == email))
            ).scalar_one_or_none()
            if user is None:
                db.add(User(
                    tenant_id=tenant.id,
                    email=email,
                    hashed_password=get_password_hash(password),
                    full_name=full_name,
                    role=role,
                    is_active=True,
                    email_verified_at=datetime.now(timezone.utc),
                ))
                print(f"[OK] Created {role.value}: {email} / {shown}")
            elif reset_passwords:
                user.hashed_password = get_password_hash(password)
                user.is_active = True
                print(f"[OK] Password reset for {email} / {shown}")
            else:
                print(f"[INFO] User exists, left unchanged: {email}")

        # Development demo data: two clients to reconcile (never in production or custom seeds).
        if not settings.is_production and not os.environ.get("SEED_ADMIN_EMAIL"):
            for name, gstin in DEMO_CLIENTS:
                exists = (
                    await db.execute(select(Client).where(Client.tenant_id == tenant.id, Client.name == name))
                ).scalar_one_or_none()
                if exists is None:
                    db.add(Client(tenant_id=tenant.id, name=name, gstin=gstin, is_active=True))
                    print(f"[OK] Created demo client: {name}" + (f" ({gstin})" if gstin else ""))

        await db.commit()

    await engine.dispose()
    print("\n[SUCCESS] Seed complete. Change any generated or demo passwords after first login.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset-passwords", action="store_true", help="reset passwords of existing seed users")
    args = parser.parse_args()
    asyncio.run(seed(args.reset_passwords))
