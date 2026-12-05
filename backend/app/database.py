"""Database connection and async session management."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings
from app.db_url import build_async_database_config, redact_database_url

logger = logging.getLogger("app.database")


def build_engine_kwargs(
    raw_url: str,
    *,
    pool_size: int | None = None,
    max_overflow: int | None = None,
    pool_timeout: int | None = None,
    pool_recycle: int | None = None,
    connect_timeout: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Build normalized async database URL and SQLAlchemy ``create_async_engine`` kwargs."""
    database_url, connect_args = build_async_database_config(raw_url)
    engine_kwargs: dict[str, Any] = {"pool_pre_ping": True}

    if "sqlite" not in database_url:
        if "timeout" not in connect_args:
            connect_args["timeout"] = connect_timeout if connect_timeout is not None else settings.DB_CONNECT_TIMEOUT
        engine_kwargs["pool_size"] = pool_size if pool_size is not None else settings.DB_POOL_SIZE
        engine_kwargs["max_overflow"] = max_overflow if max_overflow is not None else settings.DB_MAX_OVERFLOW
        engine_kwargs["pool_timeout"] = pool_timeout if pool_timeout is not None else settings.DB_POOL_TIMEOUT
        engine_kwargs["pool_recycle"] = pool_recycle if pool_recycle is not None else settings.DB_POOL_RECYCLE
        engine_kwargs["pool_use_lifo"] = True

    if connect_args:
        engine_kwargs["connect_args"] = connect_args
    return database_url, engine_kwargs


database_url, engine_kwargs = build_engine_kwargs(settings.DATABASE_URL)
engine = create_async_engine(database_url, **engine_kwargs)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy ORM models."""


async def check_database_health(timeout_seconds: float = 5.0) -> bool:
    """Verify database connectivity without exposing connection credentials."""
    try:
        async def _ping() -> None:
            async with AsyncSessionLocal() as session:
                await session.execute(text("SELECT 1"))

        await asyncio.wait_for(_ping(), timeout=timeout_seconds)
        return True
    except Exception as exc:  # pragma: no cover - exercised when database is down
        logger.warning(
            "Database health check failed for %s (%s)",
            redact_database_url(settings.DATABASE_URL),
            type(exc).__name__,
        )
        return False


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session with clean rollback."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
