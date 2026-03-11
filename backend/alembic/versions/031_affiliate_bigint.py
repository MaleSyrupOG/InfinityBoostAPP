"""Widen affiliate counter columns from INTEGER to BIGINT.

Prevents integer overflow at ~2.1 billion for high-volume affiliate
counters and gold-denominated fields.

Revision ID: 031_affiliate_bigint
Revises: 030_customer_milestones
Create Date: 2026-03-12
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "031_affiliate_bigint"
down_revision = "030_customer_milestones"
branch_labels = None
depends_on = None

# Columns to widen: (table_name, column_name)
_COLUMNS = [
    ("affiliates", "total_referrals"),
    ("affiliates", "successful_referrals"),
    ("affiliates", "total_gold_generated"),
    ("affiliates", "total_earnings"),
    ("affiliates", "available_balance"),
    ("affiliates", "lifetime_payouts"),
    ("affiliate_referrals", "total_purchases"),
    ("affiliate_referrals", "total_gold_spent"),
]


def upgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=False,
            existing_server_default=sa.text("0"),
        )


def downgrade() -> None:
    for table, column in _COLUMNS:
        op.alter_column(
            table,
            column,
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=False,
            existing_server_default=sa.text("0"),
        )
