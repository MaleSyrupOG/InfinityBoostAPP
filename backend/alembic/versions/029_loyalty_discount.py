"""Add loyalty discount snapshot fields to orders.

Stores the customer's loyalty tier and discount at order creation time
for audit trail and display purposes.

Revision ID: 029_loyalty_discount
Revises: 028_customer_loyalty
Create Date: 2026-03-11
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "029_loyalty_discount"
down_revision = "025_check_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("loyalty_discount_percentage", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("loyalty_tier_at_creation", sa.String(20), nullable=True))
    op.add_column("orders", sa.Column("loyalty_discount_gold", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "loyalty_discount_gold")
    op.drop_column("orders", "loyalty_tier_at_creation")
    op.drop_column("orders", "loyalty_discount_percentage")
