"""Tests for Neon PostgreSQL + asyncpg compatibility, SSL, pooling, and failure handling."""

import contextlib
import importlib.util
from pathlib import Path
import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import Request
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.database import build_engine_kwargs
from app.db_url import build_async_database_config, redact_database_url
from app.middleware.error_handler import generic_exception_handler


def test_url_scheme_normalization_and_unsupported_param_stripping():
    cases = [
        "  postgres://alice:secret@ep-bold-wave-12345-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require  ",
        "postgresql://alice:secret@ep-bold-wave-12345-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require&sslrootcert=system&target_session_attrs=read-write&connect_timeout=12&application_name=gst_api",
        "postgresql+psycopg2://alice:secret@ep-bold-wave-12345-pooler.us-east-2.aws.neon.tech/neondb?pgbouncer=true&sslmode=verify-full",
        "postgresql+psycopg://alice:secret@ep-bold-wave-12345-pooler.us-east-2.aws.neon.tech/neondb?ssl=true",
    ]
    for raw in cases:
        clean_url, connect_args = build_async_database_config(raw)
        assert clean_url.startswith("postgresql+asyncpg://")
        for forbidden in ("sslmode", "channel_binding", "pgbouncer", "sslrootcert", "target_session_attrs", "connect_timeout", "ssl="):
            assert forbidden not in clean_url
        assert connect_args["statement_cache_size"] == 0
        ctx = connect_args["ssl"]
        assert isinstance(ctx, ssl.SSLContext)
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
        assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2

    # Non-libpq params and connect_timeout preservation check
    url2, args2 = build_async_database_config(cases[1])
    assert "application_name=gst_api" in url2
    assert args2["timeout"] == 12


def test_neon_ssl_without_query_and_verify_modes():
    # Direct Neon host without query parameters still enforces secure TLS
    clean_url, args = build_async_database_config("postgresql://u:p@ep-quiet-123.eu-central-1.aws.neon.tech/db")
    assert clean_url == "postgresql+asyncpg://u:p@ep-quiet-123.eu-central-1.aws.neon.tech/db"
    assert args["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert args["ssl"].check_hostname is True
    assert "statement_cache_size" not in args

    # verify-ca enforces CA verification while relaxing hostname check
    _, args_ca = build_async_database_config("postgresql://u:p@db.example.com/db?sslmode=verify-ca")
    assert args_ca["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert args_ca["ssl"].check_hostname is False

    # Explicit sslmode=disable overrides host heuristic
    _, args_off = build_async_database_config("postgresql://u:p@ep-quiet-123.aws.neon.tech/db?sslmode=disable")
    assert "ssl" not in args_off


def test_local_postgres_and_sqlite_compatibility():
    # Local PostgreSQL: asyncpg scheme, no forced SSL, prepared statements preserved
    pg_url, pg_kwargs = build_engine_kwargs("postgresql://gst_user:pass@localhost:5432/gst_reconciliation")
    assert pg_url == "postgresql+asyncpg://gst_user:pass@localhost:5432/gst_reconciliation"
    assert pg_kwargs["pool_pre_ping"] is True
    assert pg_kwargs["pool_size"] == 5
    assert pg_kwargs["max_overflow"] == 5
    assert pg_kwargs["pool_recycle"] == 300
    assert pg_kwargs["pool_timeout"] == 30
    assert pg_kwargs["pool_use_lifo"] is True
    assert "ssl" not in pg_kwargs["connect_args"]
    assert pg_kwargs["connect_args"]["timeout"] == 15

    # SQLite: untouched URL, no Postgres pool args or connect_args injected
    sq_url, sq_kwargs = build_engine_kwargs("sqlite+aiosqlite:///./dev.db")
    assert sq_url == "sqlite+aiosqlite:///./dev.db"
    assert sq_kwargs == {"pool_pre_ping": True}


def test_conservative_pool_defaults():
    cfg = Settings()
    assert cfg.DB_POOL_SIZE == 5
    assert cfg.DB_MAX_OVERFLOW == 5
    assert cfg.DB_POOL_RECYCLE == 300
    assert cfg.DB_POOL_TIMEOUT == 30
    assert cfg.DB_CONNECT_TIMEOUT == 15


def test_redact_database_url_hides_credentials():
    redacted = redact_database_url(
        "postgresql://neondb_owner:SuperSecretPass!@ep-test-pooler.aws.neon.tech/neondb?sslmode=require"
    )
    assert "SuperSecretPass!" not in redacted
    assert "neondb_owner" not in redacted
    assert "***:***@ep-test-pooler.aws.neon.tech/neondb" in redacted


async def test_health_ready_handles_database_down_and_up(client, monkeypatch):
    import app.main as app_main

    monkeypatch.setattr(app_main, "check_database_health", AsyncMock(return_value=False))
    down = await client.get("/api/health/ready")
    assert down.status_code == 503
    assert down.json() == {"status": "unavailable", "database": "down"}

    monkeypatch.setattr(app_main, "check_database_health", AsyncMock(return_value=True))
    up = await client.get("/api/health/ready")
    assert up.status_code == 200
    assert up.json() == {"status": "ok", "database": "up"}


async def test_transient_db_error_returns_503_without_leaking_secrets(caplog):
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/reconciliations/sessions",
        "headers": [],
        "query_string": b"",
    }
    request = Request(scope)
    exc = OperationalError(
        "SELECT 1",
        None,
        RuntimeError("connection failed for postgresql://neondb_owner:TOPSECRET@ep-test.neon.tech/db"),
    )
    res = await generic_exception_handler(request, exc)
    assert res.status_code == 503
    assert res.headers.get("retry-after") == "5"
    assert "TOPSECRET" not in res.body.decode()
    assert "TOPSECRET" not in caplog.text


async def test_alembic_env_retries_transient_neon_wakeup_and_normalizes_url(monkeypatch):
    alembic_env_path = Path(__file__).resolve().parents[1] / "alembic" / "env.py"
    spec = importlib.util.spec_from_file_location("test_alembic_env", alembic_env_path)
    assert spec and spec.loader

    # Stub alembic.context so importing env.py does not auto-run migrations
    import alembic
    import alembic.context

    orig_context = alembic.context
    fake_cfg = SimpleNamespace(config_file_name=None, config_ini_section="alembic", get_section=lambda _: {})
    alembic.context = SimpleNamespace(
        config=fake_cfg,
        is_offline_mode=lambda: True,
        configure=lambda **_: None,
        begin_transaction=contextlib.nullcontext,
        run_migrations=lambda: None,
    )
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        alembic.context = orig_context

    captured: dict = {}
    attempts = 0
    ran_migrations = False

    class _FakeConn:
        async def __aenter__(self):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError("Neon compute waking up")
            return self

        async def __aexit__(self, *args):
            return False

        async def run_sync(self, fn):
            nonlocal ran_migrations
            ran_migrations = True

    class _FakeEngine:
        def connect(self):
            return _FakeConn()

        async def dispose(self):
            captured["disposed"] = True

    def _fake_from_config(cfg, *, prefix, poolclass, connect_args):
        captured["url"] = cfg["sqlalchemy.url"]
        captured["connect_args"] = connect_args
        return _FakeEngine()

    monkeypatch.setattr(mod, "async_engine_from_config", _fake_from_config)
    monkeypatch.setattr(mod, "get_url", lambda: "postgresql://u:SecretPass@ep-x-pooler.aws.neon.tech/neondb?sslmode=require&channel_binding=require")
    monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())

    await mod.run_async_migrations()

    assert captured["url"] == "postgresql+asyncpg://u:SecretPass@ep-x-pooler.aws.neon.tech/neondb"
    assert captured["connect_args"]["statement_cache_size"] == 0
    assert isinstance(captured["connect_args"]["ssl"], ssl.SSLContext)
    assert attempts == 2
    assert ran_migrations is True
    assert captured["disposed"] is True
