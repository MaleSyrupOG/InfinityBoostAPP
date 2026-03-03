"""Add timeout_notified_at column to orders table

Revision ID: 020_timeout_notify
Revises: 019_one_click_reorder
Create Date: 2026-03-03

Adds:
- 'timeout_notified_at' nullable TIMESTAMP column to orders table
  Used to prevent duplicate assembly timeout notifications.
"""

from alembic import op
import sqlalchemy as sa

revision = "020_timeout_notify"
down_revision = "019_one_click_reorder"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("timeout_notified_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("orders", "timeout_notified_at")
