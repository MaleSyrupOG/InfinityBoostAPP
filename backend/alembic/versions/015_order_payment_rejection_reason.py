"""Add payment_rejection_reason column to orders table

Revision ID: 015_order_payment_rejection_reason
Revises: 014_order_payment_submitted_at
Create Date: 2026-03-01

Adds:
- payment_rejection_reason TEXT nullable column to orders table
  Stores the admin-provided reason when a customer's payment claim is rejected.
  Cleared when the customer resubmits payment.
"""

import sqlalchemy as sa
from alembic import op


revision = "015_order_payment_rejection_reason"
down_revision = "014_order_payment_submitted_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("payment_rejection_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "payment_rejection_reason")
