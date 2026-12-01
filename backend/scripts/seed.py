"""Database seed script — creates a demo tenant and admin user for initial setup.

Usage:
    python scripts/seed.py

Run after: alembic upgrade head
"""

import asyncio

import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import select
import bcrypt
if not hasattr(bcrypt, "__about__"):
    class About:
        __version__ = getattr(bcrypt, "__version__", "4.0.0")
    bcrypt.__about__ = About()

from passlib.context import CryptContext
from app.config import settings
from app.models.tenant import Tenant
from app.models.user import User, UserRole

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


async def seed():
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    async_session = async_sessionmaker(engine, expire_on_commit=False)

    async with async_session() as db:
        # Check if tenant already exists
        existing = await db.execute(select(Tenant).where(Tenant.name == "Demo CA Firm"))
        tenant = existing.scalar_one_or_none()

        if not tenant:
            tenant = Tenant(name="Demo CA Firm", gstin=None, is_active=True)
            db.add(tenant)
            await db.flush()
            print(f"[OK] Created tenant: Demo CA Firm (ID: {tenant.id})")
        else:
            print(f"[INFO] Tenant already exists: {tenant.name} (ID: {tenant.id})")

        # Check if admin user exists
        existing_user = await db.execute(
            select(User).where(
                User.tenant_id == tenant.id,
                User.email == "admin@demo.com"
            )
        )
        admin = existing_user.scalar_one_or_none()

        if not admin:
            admin = User(
                tenant_id=tenant.id,
                email="admin@demo.com",
                hashed_password=pwd_context.hash("admin123"),
                full_name="Demo Administrator",
                role=UserRole.ADMIN,
                is_active=True,
            )
            db.add(admin)
            print("[OK] Created admin user: admin@demo.com / admin123")
        else:
            admin.hashed_password = pwd_context.hash("admin123")
            admin.is_active = True
            print(f"[OK] Admin user synchronized: {admin.email} / admin123")

        # Check if alternate admin user admin@gstassist.in exists
        existing_alt = await db.execute(
            select(User).where(
                User.tenant_id == tenant.id,
                User.email == "admin@gstassist.in"
            )
        )
        alt_admin = existing_alt.scalar_one_or_none()

        if not alt_admin:
            alt_admin = User(
                tenant_id=tenant.id,
                email="admin@gstassist.in",
                hashed_password=pwd_context.hash("Password123!"),
                full_name="GST Assist Administrator",
                role=UserRole.ADMIN,
                is_active=True,
            )
            db.add(alt_admin)
            print("[OK] Created alternate admin user: admin@gstassist.in / Password123!")
        else:
            alt_admin.hashed_password = pwd_context.hash("Password123!")
            alt_admin.is_active = True
            print(f"[OK] Alternate admin user synchronized: {alt_admin.email} / Password123!")

        # Create a reviewer user
        existing_reviewer = await db.execute(
            select(User).where(
                User.tenant_id == tenant.id,
                User.email == "reviewer@demo.com"
            )
        )
        reviewer = existing_reviewer.scalar_one_or_none()

        if not reviewer:
            reviewer = User(
                tenant_id=tenant.id,
                email="reviewer@demo.com",
                hashed_password=pwd_context.hash("reviewer123"),
                full_name="Demo Reviewer",
                role=UserRole.REVIEWER,
                is_active=True,
            )
            db.add(reviewer)
            print("[OK] Created reviewer user: reviewer@demo.com / reviewer123")
        else:
            reviewer.hashed_password = pwd_context.hash("reviewer123")
            reviewer.is_active = True
            print(f"[OK] Reviewer user synchronized: {reviewer.email} / reviewer123")

        await db.commit()
        print("\n[SUCCESS] Seed complete!")
        print("[WARN] Change these passwords before production use!")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
