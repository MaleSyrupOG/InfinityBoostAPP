"""Add payment_submitted_at column to orders table

Revision ID: 014_order_payment_submitted_at
Revises: 013_order_verification_code
Create Date: 2026-03-01

Adds:
- payment_submitted_at TIMESTAMP nullable column to orders table
  Tracks when the customer marks their gold payment as submitted.
  Remains NULL until customer explicitly submits; order stays PENDING.
"""

import sqlalchemy as sa
from alembic import op


revision = "014_order_payment_submitted_at"
down_revision = "013_order_verification_code"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("payment_submitted_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "payment_submitted_at")
