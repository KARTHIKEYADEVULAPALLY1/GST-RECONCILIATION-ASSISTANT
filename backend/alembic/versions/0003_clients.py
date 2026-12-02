"""Clients per firm: sessions become per client per period.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 00:00:00.000000

* new table clients (tenant_id, name, gstin, is_active)
* reconciliation_sessions.client_id (NOT NULL after back-fill) + index
* unique (tenant_id, period) -> unique (client_id, period)
* audit_action enum: + client_created, client_updated

Back-fill: every tenant that already has sessions gets one client named after the
tenant (with the tenant's GSTIN, if any), and its sessions are attached to it.
"""

from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_AUDIT_ACTIONS = ("client_created", "client_updated")


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    uuid_type = postgresql.UUID(as_uuid=True) if is_pg else sa.String(36)

    if is_pg:
        with op.get_context().autocommit_block():
            for value in NEW_AUDIT_ACTIONS:
                op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{value}'")

    op.create_table(
        "clients",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "gstin", name="uq_client_tenant_gstin"),
    )
    op.create_index("ix_clients_tenant", "clients", ["tenant_id"])

    op.add_column("reconciliation_sessions", sa.Column("client_id", uuid_type, nullable=True))

    # Back-fill one client per tenant that has sessions.
    tenants = bind.execute(
        sa.text(
            "SELECT DISTINCT t.id, t.name, t.gstin FROM tenants t "
            "JOIN reconciliation_sessions s ON s.tenant_id = t.id"
        )
    ).fetchall()
    for tenant_id, name, gstin in tenants:
        client_id = uuid.uuid4()
        bind.execute(
            sa.text("INSERT INTO clients (id, tenant_id, name, gstin, is_active) VALUES (:id, :t, :n, :g, true)"),
            {"id": client_id if is_pg else str(client_id), "t": tenant_id, "n": name, "g": gstin},
        )
        bind.execute(
            sa.text("UPDATE reconciliation_sessions SET client_id = :c WHERE tenant_id = :t"),
            {"c": client_id if is_pg else str(client_id), "t": tenant_id},
        )

    op.alter_column("reconciliation_sessions", "client_id", nullable=False)
    op.create_foreign_key(
        "fk_session_client", "reconciliation_sessions", "clients", ["client_id"], ["id"]
    )
    op.create_index("ix_session_client", "reconciliation_sessions", ["client_id"])
    op.drop_constraint("uq_session_tenant_period", "reconciliation_sessions", type_="unique")
    op.create_unique_constraint(
        "uq_session_client_period", "reconciliation_sessions", ["client_id", "period_month", "period_year"]
    )


def downgrade() -> None:
    # Only safe while each tenant still has at most one session per period.
    op.drop_constraint("uq_session_client_period", "reconciliation_sessions", type_="unique")
    op.create_unique_constraint(
        "uq_session_tenant_period", "reconciliation_sessions", ["tenant_id", "period_month", "period_year"]
    )
    op.drop_index("ix_session_client", table_name="reconciliation_sessions")
    op.drop_constraint("fk_session_client", "reconciliation_sessions", type_="foreignkey")
    op.drop_column("reconciliation_sessions", "client_id")
    op.drop_index("ix_clients_tenant", table_name="clients")
    op.drop_table("clients")
