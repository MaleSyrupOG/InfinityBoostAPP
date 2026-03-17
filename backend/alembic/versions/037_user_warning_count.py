"""Add warning_count column to users table.

Revision ID: 037_user_warning_count
Revises: 036_dispute_context_snap
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = "037_user_warning_count"
down_revision = "036_dispute_context_snap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("warning_count", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "warning_count")
