"""The firm's clients: each reconciliation session belongs to one client."""

from typing import Annotated, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies.auth import get_current_user, require_admin, require_reviewer_or_admin
from app.models.audit import AuditAction
from app.models.client import Client
from app.models.reconciliation import ReconciliationSession
from app.models.user import User
from app.schemas.client import ClientCreate, ClientResponse, ClientUpdate
from app.services.audit_service import client_ip, write_audit_log
from app.services.ingestion.normalizer import validate_gstin

router = APIRouter()


async def get_client_or_404(db: AsyncSession, client_id: UUID, tenant_id: UUID) -> Client:
    client = (
        await db.execute(select(Client).where(Client.id == client_id, Client.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    return client


def _check_gstin(gstin: Optional[str]) -> None:
    if gstin and not validate_gstin(gstin):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid GSTIN format: '{gstin}'")


async def _ensure_unique_gstin(db: AsyncSession, tenant_id: UUID, gstin: Optional[str], exclude: Optional[UUID] = None):
    if not gstin:
        return
    query = select(Client.name).where(Client.tenant_id == tenant_id, Client.gstin == gstin)
    if exclude is not None:
        query = query.where(Client.id != exclude)
    other = (await db.execute(query)).scalar_one_or_none()
    if other:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"GSTIN {gstin} is already used by client '{other}'",
        )


async def _with_stats(db: AsyncSession, clients: list[Client]) -> list[ClientResponse]:
    if not clients:
        return []
    ids = [c.id for c in clients]
    tenant_id = clients[0].tenant_id
    period_key = ReconciliationSession.period_year * 100 + ReconciliationSession.period_month
    rows = (
        await db.execute(
            select(ReconciliationSession.client_id, func.count(ReconciliationSession.id), func.max(period_key))
            .where(ReconciliationSession.client_id.in_(ids), ReconciliationSession.tenant_id == tenant_id)
            .group_by(ReconciliationSession.client_id)
        )
    ).all()
    stats = {cid: (count, latest) for cid, count, latest in rows}
    out = []
    for c in clients:
        count, latest = stats.get(c.id, (0, None))
        latest_period = f"{latest % 100:02d}/{latest // 100}" if latest else None
        out.append(ClientResponse.model_validate(c).model_copy(update={"session_count": count, "latest_period": latest_period}))
    return out


@router.get("", response_model=list[ClientResponse], summary="List the firm's clients")
async def list_clients(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    search: Optional[str] = Query(None, max_length=100, description="Match on name or GSTIN"),
    include_inactive: bool = Query(False, description="Include archived clients"),
) -> list[ClientResponse]:
    """All clients of the caller's firm, alphabetically, with session counts."""
    query = select(Client).where(Client.tenant_id == current_user.tenant_id)
    if not include_inactive:
        query = query.where(Client.is_active.is_(True))
    if search and search.strip():
        escaped = search.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = f"%{escaped}%"
        query = query.where(
            or_(func.lower(Client.name).like(term, escape="\\"), func.lower(Client.gstin).like(term, escape="\\"))
        )
    clients = (await db.execute(query.order_by(func.lower(Client.name), Client.id))).scalars().all()
    return await _with_stats(db, list(clients))


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED, summary="Add a client")
async def create_client(
    payload: ClientCreate,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> ClientResponse:
    """Add a client to the firm. GSTIN is optional but must be valid and unique within the firm."""
    _check_gstin(payload.gstin)
    await _ensure_unique_gstin(db, current_user.tenant_id, payload.gstin)

    client = Client(tenant_id=current_user.tenant_id, name=payload.name, gstin=payload.gstin, is_active=True)
    db.add(client)
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.CLIENT_CREATED,
        entity_type="Client",
        entity_id=client.id,
        new_value={"name": client.name, "gstin": client.gstin},
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(client)
    return (await _with_stats(db, [client]))[0]


@router.get("/{client_id}", response_model=ClientResponse, summary="Get a client")
async def get_client(
    client_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    client = await get_client_or_404(db, client_id, current_user.tenant_id)
    return (await _with_stats(db, [client]))[0]


@router.patch("/{client_id}", response_model=ClientResponse, summary="Edit or archive a client")
async def update_client(
    client_id: UUID,
    payload: ClientUpdate,
    current_user: Annotated[User, Depends(require_reviewer_or_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
) -> ClientResponse:
    """Rename a client, change its GSTIN, or archive / restore it.

    Archiving (``is_active=false``) needs an Administrator; archived clients keep their
    sessions but can't get new ones. A GSTIN can't change once the client has sessions,
    because uploaded GSTR-2B statements were checked against it.
    """
    client = await get_client_or_404(db, client_id, current_user.tenant_id)
    changes = payload.model_dump(exclude_unset=True)

    if "is_active" in changes and changes["is_active"] != client.is_active and current_user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an Administrator can archive or restore clients")

    if "gstin" in changes and changes["gstin"] != client.gstin:
        _check_gstin(changes["gstin"])
        await _ensure_unique_gstin(db, current_user.tenant_id, changes["gstin"], exclude=client.id)
        has_sessions = (
            await db.execute(
                select(func.count(ReconciliationSession.id)).where(
                    ReconciliationSession.client_id == client.id,
                    ReconciliationSession.tenant_id == current_user.tenant_id,
                )
            )
        ).scalar_one()
        if has_sessions and client.gstin:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The GSTIN can't be changed once the client has reconciliation sessions. Add a new client instead.",
            )

    old = {"name": client.name, "gstin": client.gstin, "is_active": client.is_active}
    if "name" in changes and changes["name"] is not None:
        client.name = changes["name"].strip()
    if "gstin" in changes:
        client.gstin = changes["gstin"]
    if "is_active" in changes and changes["is_active"] is not None:
        client.is_active = changes["is_active"]

    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.CLIENT_UPDATED,
        entity_type="Client",
        entity_id=client.id,
        old_value=old,
        new_value={"name": client.name, "gstin": client.gstin, "is_active": client.is_active},
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(client)
    return (await _with_stats(db, [client]))[0]


@router.delete("/{client_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a client without sessions")
async def delete_client(
    client_id: UUID,
    current_user: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    request: Request,
):
    """Delete a client that has no sessions (Admin only). Clients with history are archived instead."""
    client = await get_client_or_404(db, client_id, current_user.tenant_id)
    count = (
        await db.execute(
            select(func.count(ReconciliationSession.id)).where(
                ReconciliationSession.client_id == client.id,
                ReconciliationSession.tenant_id == current_user.tenant_id,
            )
        )
    ).scalar_one()
    if count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This client has reconciliation sessions. Archive it instead of deleting.",
        )
    await write_audit_log(
        db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action=AuditAction.CLIENT_UPDATED,
        entity_type="Client",
        entity_id=client.id,
        old_value={"name": client.name, "gstin": client.gstin},
        new_value={"deleted": True},
        ip_address=client_ip(request),
    )
    await db.delete(client)
    await db.commit()
    return None
