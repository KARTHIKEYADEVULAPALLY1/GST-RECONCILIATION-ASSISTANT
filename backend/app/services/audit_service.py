"""Audit logging service ensuring append-only records with exception resilience."""

import ipaddress
import logging
from functools import lru_cache
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.config import settings
from app.models.audit import AuditAction, AuditLog

logger = logging.getLogger(__name__)


async def write_audit_log(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    user_email: str,
    action: AuditAction,
    entity_type: str,
    entity_id: Optional[UUID] = None,
    old_value: Optional[dict[str, Any]] = None,
    new_value: Optional[dict[str, Any]] = None,
    session_id: Optional[UUID] = None,
    ip_address: Optional[str] = None,
) -> Optional[AuditLog]:
    """Write an immutable audit log entry.

    Appends the entry to the active AsyncSession unit of work.
    Never raises an uncaught exception so that audit recording does not abort business workflows.

    Returns:
        AuditLog instance if successfully attached, None on failure.
    """
    try:
        log = AuditLog(
            tenant_id=tenant_id,
            session_id=session_id,
            user_id=user_id,
            user_email=user_email,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            old_value=old_value,
            new_value=new_value,
            ip_address=ip_address,
        )
        db.add(log)
        return log
    except Exception as exc:
        logger.error(
            "Failed to create audit log for tenant %s action %s: %s",
            tenant_id,
            action,
            exc,
            exc_info=True,
        )
        return None


@lru_cache(maxsize=8)
def _compiled_trusted_proxies(
    entries: tuple[str, ...],
) -> tuple[
    frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address],
    tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...],
]:
    addrs: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw in entries:
        item = raw.strip()
        if not item:
            continue
        try:
            if "/" in item:
                nets.append(ipaddress.ip_network(item, strict=False))
            else:
                addrs.add(ipaddress.ip_address(item))
        except ValueError:
            continue
    return frozenset(addrs), tuple(nets)


def _is_trusted_proxy(host: Optional[str]) -> bool:
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.strip())
    except ValueError:
        return False
    addrs, nets = _compiled_trusted_proxies(tuple(settings.TRUSTED_PROXY_IPS))
    return ip in addrs or any(ip in net for net in nets)


def client_ip(request: Optional[Request]) -> Optional[str]:
    """Resolve client IP safely for audit logs and rate limiting.

    If ``request.client.host`` belongs to a configured trusted reverse proxy (e.g. Render's
    internal proxy or Docker nginx), walks ``X-Forwarded-For`` right-to-left skipping trusted
    proxies to ignore any spoofed leftmost client header. Direct untrusted peers cannot spoof
    ``X-Forwarded-For``.
    """
    if request is None or request.client is None:
        return None
    peer_host = request.client.host
    if _is_trusted_proxy(peer_host):
        xff = request.headers.get("x-forwarded-for") if request.headers else None
        if xff:
            hops = [part.strip() for part in xff.split(",") if part.strip()]
            first_valid: Optional[str] = None
            valid_hops: list[str] = []
            for hop in hops:
                try:
                    ipaddress.ip_address(hop)
                    valid_hops.append(hop)
                    if first_valid is None:
                        first_valid = hop
                except ValueError:
                    continue
            for hop in reversed(valid_hops):
                if not _is_trusted_proxy(hop):
                    return hop[:45]
            if first_valid is not None:
                return first_valid[:45]
    return peer_host[:45]
