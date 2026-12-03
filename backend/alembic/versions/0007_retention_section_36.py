"""Retention follows Section 36 CGST Act: annual-return due-date overrides, hold disposal date.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-03 00:00:00.000000

* new table annual_return_due_dates (per firm and financial year; only ever moved later)
* reconciliation_sessions: + hold_disposal_date (date the proceeding behind a released hold
  was finally disposed of)
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_pg = op.get_bind().dialect.name == "postgresql"
    uuid_type = postgresql.UUID(as_uuid=True) if is_pg else sa.String(36)

    op.create_table(
        "annual_return_due_dates",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("tenant_id", uuid_type, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("financial_year_start", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("updated_by", uuid_type, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "financial_year_start", name="uq_due_date_tenant_fy"),
    )
    op.add_column("reconciliation_sessions", sa.Column("hold_disposal_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("reconciliation_sessions", "hold_disposal_date")
    op.drop_table("annual_return_due_dates")
