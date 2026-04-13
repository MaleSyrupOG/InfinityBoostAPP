"""Add missing indexes on transactions.order_id and users.referred_by_code.

Revision ID: 048_add_missing_idx
Revises: 047_order_number_seq
Create Date: 2026-04-13
"""
from alembic import op

revision = '048_add_missing_idx'
down_revision = '047_order_number_seq'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        'ix_transactions_order_id', 'transactions', ['order_id']
    )
    op.create_index(
        'ix_users_referred_by_code', 'users', ['referred_by_code']
    )


def downgrade() -> None:
    op.drop_index('ix_users_referred_by_code', table_name='users')
    op.drop_index('ix_transactions_order_id', table_name='transactions')
