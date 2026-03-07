"""Add advertiser_commission_rate_bp to orders.

Revision ID: 023_ad_comm_bp
Revises: 022_payment_alt
Create Date: 2026-03-07
"""
from alembic import op
import sqlalchemy as sa


revision = "023_ad_comm_bp"
down_revision = "022_payment_alt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("advertiser_commission_rate_bp", sa.BigInteger(), nullable=True),
    )

    # Backfill: convert existing float commission_rate_at_completion to basis points
    op.execute("""
        UPDATE orders
        SET advertiser_commission_rate_bp = CAST(commission_rate_at_completion * 10000 AS BIGINT)
        WHERE advertiser_id IS NOT NULL
          AND commission_rate_at_completion IS NOT NULL
    """)

    # Backfill: for advertiser orders without completion rate, use default Bronze rate (2500 bp)
    op.execute("""
        UPDATE orders
        SET advertiser_commission_rate_bp = 2500
        WHERE advertiser_id IS NOT NULL
          AND commission_rate_at_completion IS NULL
          AND advertiser_commission_rate_bp IS NULL
    """)


def downgrade() -> None:
    op.drop_column("orders", "advertiser_commission_rate_bp")
