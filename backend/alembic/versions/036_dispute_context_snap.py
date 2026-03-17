"""Add context_snapshot JSON column to disputes table.

Revision ID: 036_dispute_context_snap
Revises: 035_wrong_service_cat
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = "036_dispute_context_snap"
down_revision = "035_wrong_service_cat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("disputes", sa.Column("context_snapshot", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("disputes", "context_snapshot")
