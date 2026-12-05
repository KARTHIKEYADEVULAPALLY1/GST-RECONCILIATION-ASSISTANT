"""Alembic environment configuration for async SQLAlchemy migrations."""

import asyncio
from logging.config import fileConfig
import logging

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.config import settings
from app.database import Base
from app.db_url import build_async_database_config, redact_database_url
import app.models  # noqa: F401

logger = logging.getLogger("alembic.env")

# Alembic Config object, which provides access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    """Return configured database URL."""
    return settings.DATABASE_URL


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without an active DB engine.

    Configures the context with just a URL and emits SQL DDL script to stdout.
    """
    clean_url, _ = build_async_database_config(get_url())
    url = clean_url.replace("+asyncpg", "")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute migrations against a synchronous connection wrapper."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an AsyncEngine and run migrations in online mode."""
    configuration = config.get_section(config.config_ini_section) or {}
    clean_url, connect_args = build_async_database_config(get_url())
    if "sqlite" not in clean_url and "timeout" not in connect_args:
        connect_args["timeout"] = settings.DB_CONNECT_TIMEOUT
    configuration["sqlalchemy.url"] = clean_url

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )

    last_error: Exception | None = None
    try:
        # Retry transient startup connection errors (e.g. Neon scale-to-zero cold wakeups).
        for attempt in range(1, 4):
            try:
                async with connectable.connect() as connection:
                    await connection.run_sync(do_run_migrations)
                return
            except (OSError, TimeoutError, OperationalError, InterfaceError) as exc:
                last_error = exc
                if attempt == 3:
                    break
                delay = float(attempt)
                logger.warning(
                    "Database connection attempt %d/3 for %s failed (%s); retrying in %.0fs",
                    attempt,
                    redact_database_url(clean_url),
                    type(exc).__name__,
                    delay,
                )
                await asyncio.sleep(delay)
        assert last_error is not None
        raise RuntimeError(
            f"Unable to connect to database {redact_database_url(clean_url)} for migrations ({type(last_error).__name__})"
        ) from last_error
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
