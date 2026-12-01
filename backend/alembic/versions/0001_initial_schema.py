"""Initial database schema migration with tables, indexes, and immutability rules.

Revision ID: 0001
Revises: None
Create Date: 2026-11-10 00:00:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Tenants Table
    op.create_table(
        'tenants',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('gstin', sa.String(length=15), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_tenants_gstin', 'tenants', ['gstin'], unique=False)

    # 2. Users Table
    user_role_enum = sa.Enum('admin', 'reviewer', 'viewer', name='user_role')
    op.create_table(
        'users',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('hashed_password', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=False),
        sa.Column('role', user_role_enum, server_default='reviewer', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'email', name='uq_user_tenant_email'),
    )
    op.create_index('ix_users_tenant_id', 'users', ['tenant_id'], unique=False)

    # 3. Reconciliation Sessions Table
    session_status_enum = sa.Enum(
        'draft',
        'files_uploaded',
        'validation_pending',
        'matching_in_progress',
        'review_pending',
        'completed',
        name='session_status',
    )
    op.create_table(
        'reconciliation_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('period_month', sa.Integer(), nullable=False),
        sa.Column('period_year', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('status', session_status_enum, server_default='draft', nullable=False),
        sa.Column('pr_filename', sa.String(length=255), nullable=True),
        sa.Column('gstr2b_filename', sa.String(length=255), nullable=True),
        sa.Column('pr_record_count', sa.Integer(), nullable=True),
        sa.Column('gstr2b_record_count', sa.Integer(), nullable=True),
        sa.Column('created_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'period_month', 'period_year', name='uq_session_tenant_period'),
    )
    op.create_index('ix_session_tenant', 'reconciliation_sessions', ['tenant_id'], unique=False)

    # 4. Purchase Register Records Table
    op.create_table(
        'pr_records',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('reconciliation_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('row_number', sa.Integer(), nullable=False),
        sa.Column('supplier_gstin', sa.String(length=15), nullable=False),
        sa.Column('supplier_name', sa.String(length=255), nullable=True),
        sa.Column('invoice_number', sa.String(length=100), nullable=False),
        sa.Column('invoice_number_normalized', sa.String(length=100), nullable=False),
        sa.Column('invoice_date', sa.Date(), nullable=True),
        sa.Column('taxable_value', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('igst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('cgst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('sgst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('total_tax', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('raw_data', postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite'), nullable=True),
    )
    op.create_index('ix_pr_records_session_id', 'pr_records', ['session_id'], unique=False)
    op.create_index('ix_pr_records_tenant_id', 'pr_records', ['tenant_id'], unique=False)
    op.create_index(
        'ix_pr_session_gstin_invno',
        'pr_records',
        ['session_id', 'supplier_gstin', 'invoice_number_normalized'],
        unique=False,
    )

    # 5. GSTR-2B Records Table
    op.create_table(
        'gstr2b_records',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('reconciliation_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('supplier_gstin', sa.String(length=15), nullable=False),
        sa.Column('supplier_name', sa.String(length=255), nullable=True),
        sa.Column('invoice_number', sa.String(length=100), nullable=False),
        sa.Column('invoice_number_normalized', sa.String(length=100), nullable=False),
        sa.Column('invoice_date', sa.Date(), nullable=True),
        sa.Column('document_type', sa.String(length=50), nullable=True),
        sa.Column('reverse_charge', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('place_of_supply', sa.String(length=100), nullable=True),
        sa.Column('taxable_value', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('igst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('cgst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('sgst', sa.Numeric(precision=15, scale=2), server_default='0.00', nullable=False),
        sa.Column('total_tax', sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column('raw_data', postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite'), nullable=True),
    )
    op.create_index('ix_gstr2b_records_session_id', 'gstr2b_records', ['session_id'], unique=False)
    op.create_index('ix_gstr2b_records_tenant_id', 'gstr2b_records', ['tenant_id'], unique=False)
    op.create_index(
        'ix_gstr2b_session_gstin_invno',
        'gstr2b_records',
        ['session_id', 'supplier_gstin', 'invoice_number_normalized'],
        unique=False,
    )

    # 6. Match Results Table
    match_status_enum = sa.Enum(
        'matched',
        'amount_mismatch',
        'invoice_no_mismatch',
        'pr_only',
        'gstr2b_only',
        'duplicate_in_pr',
        'duplicate_in_gstr2b',
        'manually_linked',
        'accepted_by_reviewer',
        'rejected_by_reviewer',
        'matched_with_tolerance',
        name='match_status',
    )
    op.create_table(
        'match_results',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('reconciliation_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('pr_record_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('pr_records.id', ondelete='SET NULL'), nullable=True),
        sa.Column('gstr2b_record_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('gstr2b_records.id', ondelete='SET NULL'), nullable=True),
        sa.Column('match_status', match_status_enum, nullable=False),
        sa.Column('taxable_diff', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('tax_diff', sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column('mismatch_reason', sa.Text(), nullable=True),
        sa.Column('reviewer_note', sa.Text(), nullable=True),
        sa.Column('reviewed_by', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_match_results_session_id', 'match_results', ['session_id'], unique=False)
    op.create_index('ix_match_results_tenant_id', 'match_results', ['tenant_id'], unique=False)
    op.create_index('ix_match_results_pr_record_id', 'match_results', ['pr_record_id'], unique=False)
    op.create_index('ix_match_results_gstr2b_record_id', 'match_results', ['gstr2b_record_id'], unique=False)
    op.create_index(
        'ix_match_results_session_status',
        'match_results',
        ['session_id', 'match_status'],
        unique=False,
    )

    # 7. Append-Only Audit Logs Table
    audit_action_enum = sa.Enum(
        'session_created',
        'file_uploaded',
        'matching_started',
        'matching_completed',
        'match_accepted',
        'match_rejected',
        'manual_link_created',
        'report_generated',
        'user_created',
        'user_updated',
        name='audit_action',
    )
    op.create_table(
        'audit_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('session_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('reconciliation_sessions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('user_email', sa.String(length=255), nullable=False),
        sa.Column('action', audit_action_enum, nullable=False),
        sa.Column('entity_type', sa.String(length=100), nullable=False),
        sa.Column('entity_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('old_value', postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite'), nullable=True),
        sa.Column('new_value', postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite'), nullable=True),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_audit_logs_tenant_id', 'audit_logs', ['tenant_id'], unique=False)
    op.create_index('ix_audit_logs_session', 'audit_logs', ['session_id'], unique=False)
    op.create_index(
        'ix_audit_logs_tenant_created',
        'audit_logs',
        ['tenant_id', sa.text('created_at DESC')],
        unique=False,
    )

    # 8. PostgreSQL Rules for AuditLog Immutability
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("CREATE OR REPLACE RULE audit_logs_no_update AS ON UPDATE TO audit_logs DO INSTEAD NOTHING;")
        op.execute("CREATE OR REPLACE RULE audit_logs_no_delete AS ON DELETE TO audit_logs DO INSTEAD NOTHING;")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("DROP RULE IF EXISTS audit_logs_no_delete ON audit_logs;")
        op.execute("DROP RULE IF EXISTS audit_logs_no_update ON audit_logs;")

    op.drop_table('audit_logs')
    op.drop_table('match_results')
    op.drop_table('gstr2b_records')
    op.drop_table('pr_records')
    op.drop_table('reconciliation_sessions')
    op.drop_table('users')
    op.drop_table('tenants')

    # Drop Enums
    sa.Enum(name='audit_action').drop(bind, checkfirst=True)
    sa.Enum(name='match_status').drop(bind, checkfirst=True)
    sa.Enum(name='session_status').drop(bind, checkfirst=True)
    sa.Enum(name='user_role').drop(bind, checkfirst=True)
