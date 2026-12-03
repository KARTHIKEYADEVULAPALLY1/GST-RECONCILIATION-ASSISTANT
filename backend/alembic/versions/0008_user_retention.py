"""User account retention and clean-up of spent email-link records.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-03 00:00:00.000000

* users: + deactivated_at, anonymised_at. Users already deactivated get deactivated_at = the
  time of this migration (their real deactivation date isn't recorded), so their retention
  period starts now rather than at some guessed earlier date.
* tenants: + user_retention_months (default 24)
* audit_action enum: + user_anonymised
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE audit_action ADD VALUE IF NOT EXISTS 'user_anonymised'")

    op.add_column("users", sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("anonymised_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "tenants", sa.Column("user_retention_months", sa.Integer(), server_default=sa.text("24"), nullable=False)
    )
    users = sa.table("users", sa.column("is_active", sa.Boolean()), sa.column("deactivated_at", sa.DateTime(timezone=True)))
    op.execute(users.update().where(users.c.is_active.is_(False)).values(deactivated_at=sa.func.now()))


def downgrade() -> None:
    # The 'user_anonymised' enum value stays (PostgreSQL can't drop enum values); audit rows
    # that use it are kept, as the audit table is append-only.
    op.drop_column("tenants", "user_retention_months")
    op.drop_column("users", "anonymised_at")
    op.drop_column("users", "deactivated_at")
