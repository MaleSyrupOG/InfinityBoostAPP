"""Add updated_at column to reviews table.

Revision ID: 026_review_updated_at
Revises: 025_tier_cfg_hist
Create Date: 2026-03-09
"""

from alembic import op
import sqlalchemy as sa

revision = "026_review_updated_at"
down_revision = "025_tier_cfg_hist"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reviews", sa.Column("updated_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("reviews", "updated_at")
