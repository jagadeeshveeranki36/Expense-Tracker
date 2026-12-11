"""Initial schema, canonical USD currency normalization, login_attempts table, and composite indexes.

Revision ID: 0001_initial_currency
Revises:
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = '0001_initial_currency'
down_revision = None
branch_labels = None
depends_on = None

FALLBACK_RATES = {
    'USD': 1.0,
    'EUR': 0.92,
    'GBP': 0.79,
    'INR': 83.3,
    'JPY': 156.0,
    'AUD': 1.50,
    'CAD': 1.36,
    'CNY': 7.24,
}


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # 1. Users table
    if 'users' not in existing_tables:
        op.create_table(
            'users',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('username', sa.String(length=64), nullable=False),
            sa.Column('email', sa.String(length=120), nullable=False),
            sa.Column('password_hash', sa.String(length=128), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.Column('profile_pic', sa.String(length=256), nullable=True),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('bank_name', sa.String(length=100), nullable=True),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_users_username', 'users', ['username'], unique=True)
        op.create_index('ix_users_email', 'users', ['email'], unique=True)
    else:
        user_cols = {c['name'] for c in inspector.get_columns('users')}
        if 'bank_name' not in user_cols:
            with op.batch_alter_table('users') as batch_op:
                batch_op.add_column(sa.Column('bank_name', sa.String(length=100), nullable=True, server_default='Primary Bank'))

    # 2. Expenses table + USD normalization columns + composite indexes
    if 'expenses' not in existing_tables:
        op.create_table(
            'expenses',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('amount', sa.Float(), nullable=False),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('original_amount', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('base_amount_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('exchange_rate', sa.Float(), nullable=False, server_default='1.0'),
            sa.Column('category', sa.String(length=50), nullable=False),
            sa.Column('description', sa.String(length=255), nullable=True),
            sa.Column('date', sa.Date(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_expenses_category', 'expenses', ['category'], unique=False)
        op.create_index('ix_expenses_date', 'expenses', ['date'], unique=False)
        op.create_index('ix_expenses_user_date', 'expenses', ['user_id', 'date'], unique=False)
        op.create_index('ix_expenses_user_cat_date', 'expenses', ['user_id', 'category', 'date'], unique=False)
    else:
        exp_cols = {c['name'] for c in inspector.get_columns('expenses')}
        added_exp_currency = 'currency' not in exp_cols
        with op.batch_alter_table('expenses') as batch_op:
            if added_exp_currency:
                batch_op.add_column(sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'))
            if 'original_amount' not in exp_cols:
                batch_op.add_column(sa.Column('original_amount', sa.Float(), nullable=False, server_default='0.0'))
            if 'base_amount_usd' not in exp_cols:
                batch_op.add_column(sa.Column('base_amount_usd', sa.Float(), nullable=False, server_default='0.0'))
            if 'exchange_rate' not in exp_cols:
                batch_op.add_column(sa.Column('exchange_rate', sa.Float(), nullable=False, server_default='1.0'))

        # Backfill canonical USD & exchange_rate for legacy rows
        rows = conn.execute(sa.text(
            "SELECT e.id, e.amount, e.original_amount, e.currency, u.currency "
            "FROM expenses e JOIN users u ON e.user_id = u.id"
        )).fetchall()
        for exp_id, amt, orig_amt, exp_cur, user_cur in rows:
            cur = (user_cur or 'USD') if added_exp_currency else (exp_cur or user_cur or 'USD')
            orig = orig_amt if (orig_amt and orig_amt > 0) else (amt or 0.0)
            rate = FALLBACK_RATES.get(cur, 1.0)
            base_usd = (orig / rate) if rate > 0 else orig
            conn.execute(
                sa.text(
                    "UPDATE expenses SET original_amount = :orig, currency = :cur, "
                    "exchange_rate = :rate, base_amount_usd = :usd WHERE id = :id"
                ),
                {'orig': orig, 'cur': cur, 'rate': rate, 'usd': base_usd, 'id': exp_id},
            )

        existing_idx = {idx['name'] for idx in inspector.get_indexes('expenses')}
        if 'ix_expenses_user_date' not in existing_idx:
            op.create_index('ix_expenses_user_date', 'expenses', ['user_id', 'date'], unique=False)
        if 'ix_expenses_user_cat_date' not in existing_idx:
            op.create_index('ix_expenses_user_cat_date', 'expenses', ['user_id', 'category', 'date'], unique=False)

    # 3. Budgets table + currency-safe columns + index
    if 'budgets' not in existing_tables:
        op.create_table(
            'budgets',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('category', sa.String(length=50), nullable=False),
            sa.Column('monthly_limit', sa.Float(), nullable=False),
            sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'),
            sa.Column('base_limit_usd', sa.Float(), nullable=False, server_default='0.0'),
            sa.Column('month', sa.Integer(), nullable=False),
            sa.Column('year', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id', 'category', 'month', 'year', name='_user_category_month_year_uc'),
        )
        op.create_index('ix_budgets_user_year_month', 'budgets', ['user_id', 'year', 'month'], unique=False)
    else:
        b_cols = {c['name'] for c in inspector.get_columns('budgets')}
        with op.batch_alter_table('budgets') as batch_op:
            if 'currency' not in b_cols:
                batch_op.add_column(sa.Column('currency', sa.String(length=10), nullable=False, server_default='USD'))
            if 'base_limit_usd' not in b_cols:
                batch_op.add_column(sa.Column('base_limit_usd', sa.Float(), nullable=False, server_default='0.0'))

        b_rows = conn.execute(sa.text(
            "SELECT b.id, b.monthly_limit, u.currency FROM budgets b JOIN users u ON b.user_id = u.id"
        )).fetchall()
        for b_id, limit_val, user_cur in b_rows:
            cur = user_cur or 'USD'
            rate = FALLBACK_RATES.get(cur, 1.0)
            base_usd = (limit_val / rate) if rate > 0 else limit_val
            conn.execute(
                sa.text("UPDATE budgets SET currency = :cur, base_limit_usd = :usd WHERE id = :id"),
                {'cur': cur, 'usd': base_usd, 'id': b_id},
            )

        existing_b_idx = {idx['name'] for idx in inspector.get_indexes('budgets')}
        if 'ix_budgets_user_year_month' not in existing_b_idx:
            op.create_index('ix_budgets_user_year_month', 'budgets', ['user_id', 'year', 'month'], unique=False)

    # 4. LoginAttempt table for server-side lockout + exponential backoff
    if 'login_attempts' not in existing_tables:
        op.create_table(
            'login_attempts',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('ip_address', sa.String(length=64), nullable=False),
            sa.Column('email', sa.String(length=120), nullable=False),
            sa.Column('failed_count', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('locked_until', sa.DateTime(), nullable=True),
            sa.Column('last_attempt_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('ip_address', 'email', name='_ip_email_uc'),
        )
        op.create_index('ix_login_attempts_ip_email', 'login_attempts', ['ip_address', 'email'], unique=False)


def downgrade():
    op.drop_table('login_attempts')
    op.drop_table('budgets')
    op.drop_table('expenses')
    op.drop_table('users')
