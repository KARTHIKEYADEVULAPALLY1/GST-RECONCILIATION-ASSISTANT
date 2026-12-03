"""Data retention and legal hold.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03 00:00:00.000000

* clients: + retention_months (default 72)
* reconciliation_sessions: + legal_hold, legal_hold_reason, legal_hold_by (FK users, SET NULL), legal_hold_at
* tenants: + auto_delete_expired (default false)
* audit_action enum: + retention_updated, legal_hold_set, legal_hold_released, retention_deleted
* audit_logs.session_id: drop the foreign key. Its ON DELETE SET NULL action is an UPDATE,
  which the append-only rule (migration 0001) rewrites into nothing, so PostgreSQL refused
  to delete any session that had audit entries. Entries now keep the deleted session's id.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_AUDIT_ACTIONS = ("retention_updated", "legal_hold_set", "legal_hold_released", "retention_deleted")


def upgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"
    if is_pg:
        with op.get_context().autocommit_block():
            for value in NEW_AUDIT_ACTIONS:
                op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{value}'")
        op.drop_constraint("audit_logs_session_id_fkey", "audit_logs", type_="foreignkey")
    uuid_type = postgresql.UUID(as_uuid=True) if is_pg else sa.String(36)

    op.add_column("clients", sa.Column("retention_months", sa.Integer(), server_default=sa.text("72"), nullable=False))
    op.add_column("tenants", sa.Column("auto_delete_expired", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column(
        "reconciliation_sessions", sa.Column("legal_hold", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("reconciliation_sessions", sa.Column("legal_hold_reason", sa.Text(), nullable=True))
    op.add_column("reconciliation_sessions", sa.Column("legal_hold_by", uuid_type, nullable=True))
    op.add_column("reconciliation_sessions", sa.Column("legal_hold_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_session_legal_hold_by", "reconciliation_sessions", "users", ["legal_hold_by"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_session_legal_hold_by", "reconciliation_sessions", type_="foreignkey")
    op.drop_column("reconciliation_sessions", "legal_hold_at")
    op.drop_column("reconciliation_sessions", "legal_hold_by")
    op.drop_column("reconciliation_sessions", "legal_hold_reason")
    op.drop_column("reconciliation_sessions", "legal_hold")
    op.drop_column("tenants", "auto_delete_expired")
    op.drop_column("clients", "retention_months")
    if op.get_bind().dialect.name == "postgresql":
        # NOT VALID: audit entries of sessions deleted meanwhile keep their ids (they can't be
        # updated), so only new rows are checked. Enum values can't be removed in PostgreSQL.
        op.execute(
            "ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_session_id_fkey FOREIGN KEY (session_id) "
            "REFERENCES reconciliation_sessions (id) ON DELETE SET NULL NOT VALID"
        )
