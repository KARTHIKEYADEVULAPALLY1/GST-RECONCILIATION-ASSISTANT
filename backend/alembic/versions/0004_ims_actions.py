"""IMS action overrides on GSTR-2B records.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02 00:00:00.000000

* gstr2b_records: + ims_action, ims_note, ims_updated_by (FK users, SET NULL), ims_updated_at
* audit_action enum: + ims_action_set
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE audit_action ADD VALUE IF NOT EXISTS 'ims_action_set'")
    uuid_type = postgresql.UUID(as_uuid=True) if is_pg else sa.String(36)

    op.add_column("gstr2b_records", sa.Column("ims_action", sa.String(length=10), nullable=True))
    op.add_column("gstr2b_records", sa.Column("ims_note", sa.Text(), nullable=True))
    op.add_column("gstr2b_records", sa.Column("ims_updated_by", uuid_type, nullable=True))
    op.add_column("gstr2b_records", sa.Column("ims_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_gstr2b_ims_updated_by", "gstr2b_records", "users", ["ims_updated_by"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_gstr2b_ims_updated_by", "gstr2b_records", type_="foreignkey")
    op.drop_column("gstr2b_records", "ims_updated_at")
    op.drop_column("gstr2b_records", "ims_updated_by")
    op.drop_column("gstr2b_records", "ims_note")
    op.drop_column("gstr2b_records", "ims_action")
