"""Database URL normalisation for async SQLAlchemy + asyncpg (including Neon PostgreSQL)."""

from __future__ import annotations

import ssl
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_PG_SCHEMES = {"postgres", "postgresql", "postgresql+psycopg2", "postgresql+psycopg"}
_SSL_MODES_REQUIRING_TLS = {"require", "verify-ca", "verify-full", "prefer", "allow", "true", "1"}
_LIBPQ_ONLY_PARAMS = {
    "sslcert",
    "sslkey",
    "sslpassword",
    "gssencmode",
    "target_session_attrs",
}


def _build_ssl_context(*, verify_hostname: bool = True, cafile: str | None = None) -> ssl.SSLContext:
    """Create a hardened TLS 1.2+ SSLContext for asyncpg connections."""
    ctx = ssl.create_default_context(cafile=cafile)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = verify_hostname
    return ctx


def redact_database_url(raw_url: str) -> str:
    """Return ``raw_url`` with any username/password replaced so logs never expose secrets."""
    stripped = raw_url.strip()
    parts = urlsplit(stripped)
    if not parts.netloc or "@" not in parts.netloc:
        return stripped
    _, host_part = parts.netloc.rsplit("@", 1)
    return urlunsplit((parts.scheme, f"***:***@{host_part}", parts.path, "", ""))


def build_async_database_config(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Normalise a SQLAlchemy database URL for async drivers and extract ``connect_args``.

    Supports standard ``postgresql+asyncpg://`` URLs as well as raw Neon / Render URLs such as
    ``postgresql://user:pass@ep-xxx-pooler.aws.neon.tech/neondb?sslmode=require&channel_binding=require``.
    """
    stripped = raw_url.strip()
    parts = urlsplit(stripped)
    scheme = parts.scheme.lower()
    if scheme in _PG_SCHEMES:
        scheme = "postgresql+asyncpg"

    if not scheme.startswith("postgresql"):
        return stripped, {}

    connect_args: dict[str, Any] = {}
    filtered_query: list[tuple[str, str]] = []
    ssl_requested = False
    ssl_disabled = False
    verify_hostname = True
    cafile: str | None = None
    pgbouncer_requested = False

    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        k = key.lower()
        v = value.strip()
        v_lower = v.lower()
        if k in {"sslmode", "ssl"}:
            if v_lower in {"disable", "false", "0"}:
                ssl_disabled = True
            elif v_lower in _SSL_MODES_REQUIRING_TLS:
                ssl_requested = True
                if v_lower == "verify-ca":
                    verify_hostname = False
            continue
        if k == "sslrootcert":
            if v and v_lower != "system":
                cafile = v
                ssl_requested = True
            continue
        if k == "channel_binding":
            # asyncpg does not accept libpq's channel_binding parameter.
            continue
        if k == "pgbouncer":
            if v_lower in {"true", "1", "yes"}:
                pgbouncer_requested = True
            continue
        if k == "connect_timeout":
            try:
                parsed_timeout = int(v)
                if parsed_timeout > 0:
                    connect_args["timeout"] = parsed_timeout
            except ValueError:
                pass
            continue
        if k in _LIBPQ_ONLY_PARAMS:
            continue
        filtered_query.append((key, value))

    hostname = (parts.hostname or "").lower()
    if (ssl_requested or hostname.endswith(".neon.tech")) and not ssl_disabled:
        connect_args["ssl"] = _build_ssl_context(verify_hostname=verify_hostname, cafile=cafile)

    if pgbouncer_requested or "-pooler." in hostname:
        # PgBouncer transaction pooling (Neon -pooler endpoints) forbids asyncpg prepared statements.
        connect_args["statement_cache_size"] = 0

    clean_url = urlunsplit((scheme, parts.netloc, parts.path, urlencode(filtered_query), parts.fragment))
    return clean_url, connect_args
