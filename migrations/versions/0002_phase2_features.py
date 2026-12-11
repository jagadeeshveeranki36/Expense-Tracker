"""Phase 2 schema: verification fields, categories, tags, attachments, incomes, recurring, goals, audit logs, revoked tokens.

Revision ID: 0002_phase2_features
Revises: 0001_initial_currency
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0002_phase2_features'
down_revision = '0001_initial_currency'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    if 'users' in existing_tables:
        user_cols = {c['name'] for c in inspector.get_columns('users')}
        if 'email_verified' not in user_cols:
            op.add_column('users', sa.Column('email_verified', sa.Boolean(), nullable=False, server_default=sa.false()))
        if 'email_verified_at' not in user_cols:
            op.add_column('users', sa.Column('email_verified_at', sa.DateTime(), nullable=True))

    if 'custom_categories' not in existing_tables:
        op.create_table(
            'custom_categories',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('name', sa.String(length=50), nullable=False),
            sa.Column('icon', sa.String(length=50), nullable=False, server_default='tag'),
            sa.Column('color', sa.String(length=20), nullable=False, server_default='#6366f1'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.UniqueConstraint('user_id', 'name', name='uq_custom_categories_user_name'),
        )
        op.create_index('ix_custom_categories_user_id', 'custom_categories', ['user_id'])

    if 'tags' not in existing_tables:
        op.create_table(
            'tags',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('name', sa.String(length=40), nullable=False),
            sa.Column('color', sa.String(length=20), nullable=False, server_default='#38bdf8'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.UniqueConstraint('user_id', 'name', name='uq_tags_user_name'),
        )
        op.create_index('ix_tags_user_id', 'tags', ['user_id'])

    if 'recurring_expenses' not in existing_tables:
        op.create_table(
            'recurring_expenses',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('original_amount', sa.Float(), nullable=False),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('base_amount_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('exchange_rate', sa.Float(), nullable=False, server_default='1.0'),
            sa.Column('category', sa.String(length=50), nullable=False),
            sa.Column('description', sa.String(length=255), nullable=True),
            sa.Column('frequency', sa.String(length=20), nullable=False, server_default='monthly'),
            sa.Column('next_run_date', sa.Date(), nullable=False),
            sa.Column('last_run_at', sa.DateTime(), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_recurring_user_active', 'recurring_expenses', ['user_id', 'is_active'])
        op.create_index('ix_recurring_active_next', 'recurring_expenses', ['is_active', 'next_run_date'])

    if 'expenses' in existing_tables:
        exp_cols = {c['name'] for c in inspector.get_columns('expenses')}
        if 'recurring_id' not in exp_cols:
            op.add_column('expenses', sa.Column('recurring_id', sa.Integer(), nullable=True))

    if 'expense_tags' not in existing_tables:
        op.create_table(
            'expense_tags',
            sa.Column('expense_id', sa.Integer(), sa.ForeignKey('expenses.id', ondelete='CASCADE'), primary_key=True),
            sa.Column('tag_id', sa.Integer(), sa.ForeignKey('tags.id', ondelete='CASCADE'), primary_key=True),
        )

    if 'attachments' not in existing_tables:
        op.create_table(
            'attachments',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('expense_id', sa.Integer(), sa.ForeignKey('expenses.id', ondelete='CASCADE'), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('stored_filename', sa.String(length=256), nullable=False, unique=True),
            sa.Column('original_filename', sa.String(length=255), nullable=False),
            sa.Column('content_type', sa.String(length=100), nullable=False),
            sa.Column('size_bytes', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_attachments_expense_id', 'attachments', ['expense_id'])
        op.create_index('ix_attachments_user_id', 'attachments', ['user_id'])

    if 'incomes' not in existing_tables:
        op.create_table(
            'incomes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('amount', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('original_amount', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('base_amount_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('exchange_rate', sa.Float(), nullable=False, server_default='1.0'),
            sa.Column('source', sa.String(length=80), nullable=False, server_default='Salary'),
            sa.Column('description', sa.String(length=255), nullable=True),
            sa.Column('date', sa.Date(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_incomes_user_date', 'incomes', ['user_id', 'date'])

    if 'savings_goals' not in existing_tables:
        op.create_table(
            'savings_goals',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('title', sa.String(length=100), nullable=False),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('target_amount', sa.Float(), nullable=False),
            sa.Column('base_target_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('current_amount', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('base_current_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('target_date', sa.Date(), nullable=True),
            sa.Column('icon', sa.String(length=50), nullable=False, server_default='target'),
            sa.Column('color', sa.String(length=20), nullable=False, server_default='#10b981'),
            sa.Column('is_completed', sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column('completed_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_savings_goals_user_id', 'savings_goals', ['user_id'])

    if 'audit_logs' not in existing_tables:
        op.create_table(
            'audit_logs',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
            sa.Column('action', sa.String(length=64), nullable=False),
            sa.Column('ip_address', sa.String(length=64), nullable=True),
            sa.Column('user_agent', sa.String(length=255), nullable=True),
            sa.Column('details', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_audit_logs_action', 'audit_logs', ['action'])
        op.create_index('ix_audit_logs_user_created', 'audit_logs', ['user_id', 'created_at'])

    if 'revoked_tokens' not in existing_tables:
        op.create_table(
            'revoked_tokens',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('jti', sa.String(length=64), nullable=False, unique=True),
            sa.Column('token_type', sa.String(length=16), nullable=False, server_default='refresh'),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('revoked_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_revoked_tokens_jti', 'revoked_tokens', ['jti'], unique=True)


def downgrade():
    op.drop_table('revoked_tokens')
    op.drop_table('audit_logs')
    op.drop_table('savings_goals')
    op.drop_table('incomes')
    op.drop_table('attachments')
    op.drop_table('expense_tags')
    op.drop_table('recurring_expenses')
    op.drop_table('tags')
    op.drop_table('custom_categories')
