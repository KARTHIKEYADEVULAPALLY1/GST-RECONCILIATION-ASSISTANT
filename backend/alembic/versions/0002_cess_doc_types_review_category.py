"""CESS and document-type columns, engine verdict on match results, session sign-off data.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02 00:00:00.000000

* pr_records: + document_type, + cess
* gstr2b_records: + row_number, + source_sheet, + itc_availability, + cess
* match_results: + original_status (engine verdict, back-filled) + index
* reconciliation_sessions: + match_tolerance, + pr_import_errors, + gstr2b_import_errors
* audit_action enum: + session_completed, session_reopened, session_deleted, match_review_reset
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_AUDIT_ACTIONS = ("session_completed", "session_reopened", "session_deleted", "match_review_reset")
REVIEW_STATUSES = ("accepted_by_reviewer", "rejected_by_reviewer", "manually_linked")


def _json_type():
    return postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        # ALTER TYPE ... ADD VALUE cannot run inside a transaction block on older servers.
        with op.get_context().autocommit_block():
            for value in NEW_AUDIT_ACTIONS:
                op.execute(f"ALTER TYPE audit_action ADD VALUE IF NOT EXISTS '{value}'")

    zero = sa.text("0.00")
    op.add_column("pr_records", sa.Column("document_type", sa.String(length=50), nullable=True))
    op.add_column("pr_records", sa.Column("cess", sa.Numeric(15, 2), server_default=zero, nullable=False))

    op.add_column("gstr2b_records", sa.Column("row_number", sa.Integer(), nullable=True))
    op.add_column("gstr2b_records", sa.Column("source_sheet", sa.String(length=100), nullable=True))
    op.add_column("gstr2b_records", sa.Column("itc_availability", sa.String(length=20), nullable=True))
    op.add_column("gstr2b_records", sa.Column("cess", sa.Numeric(15, 2), server_default=zero, nullable=False))

    op.add_column("reconciliation_sessions", sa.Column("match_tolerance", sa.Numeric(15, 2), nullable=True))
    op.add_column("reconciliation_sessions", sa.Column("pr_import_errors", _json_type(), nullable=True))
    op.add_column("reconciliation_sessions", sa.Column("gstr2b_import_errors", _json_type(), nullable=True))

    match_status_type = postgresql.ENUM(name="match_status", create_type=False) if is_pg else sa.String(50)
    op.add_column("match_results", sa.Column("original_status", match_status_type, nullable=True))

    # Back-fill the engine verdict. Rows never reviewed keep their status; reviewed rows are
    # classified from the record pairing and the stored differences / reason text (the same
    # heuristic the summary endpoint used before this column existed).
    review_list = ", ".join(f"'{s}'" for s in REVIEW_STATUSES)
    cast = "::match_status" if is_pg else ""
    op.execute(
        f"""
        UPDATE match_results SET original_status = CASE
            WHEN match_status NOT IN ({review_list}) THEN match_status{'::text' if is_pg else ''}
            WHEN pr_record_id IS NOT NULL AND gstr2b_record_id IS NULL THEN
                CASE WHEN lower(coalesce(mismatch_reason, '')) LIKE '%duplicate%'
                     THEN 'duplicate_in_pr' ELSE 'pr_only' END
            WHEN pr_record_id IS NULL AND gstr2b_record_id IS NOT NULL THEN
                CASE WHEN lower(coalesce(mismatch_reason, '')) LIKE '%duplicate%'
                     THEN 'duplicate_in_gstr2b' ELSE 'gstr2b_only' END
            WHEN coalesce(taxable_diff, 0) <> 0 OR coalesce(tax_diff, 0) <> 0
                 OR lower(coalesce(mismatch_reason, '')) LIKE '%difference%' THEN 'amount_mismatch'
            ELSE 'matched'
        END{cast}
        """
    )
    op.create_index("ix_match_results_session_original", "match_results", ["session_id", "original_status"])


def downgrade() -> None:
    op.drop_index("ix_match_results_session_original", table_name="match_results")
    op.drop_column("match_results", "original_status")
    op.drop_column("reconciliation_sessions", "gstr2b_import_errors")
    op.drop_column("reconciliation_sessions", "pr_import_errors")
    op.drop_column("reconciliation_sessions", "match_tolerance")
    op.drop_column("gstr2b_records", "cess")
    op.drop_column("gstr2b_records", "itc_availability")
    op.drop_column("gstr2b_records", "source_sheet")
    op.drop_column("gstr2b_records", "row_number")
    op.drop_column("pr_records", "cess")
    op.drop_column("pr_records", "document_type")
    # PostgreSQL cannot drop individual enum values; the extra audit_action values are harmless.
