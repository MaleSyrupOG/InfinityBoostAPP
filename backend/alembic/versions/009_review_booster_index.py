"""Add composite index on reviews for booster reviews endpoint

Revision ID: 009_review_booster_index
Revises: 008_plain_description
Create Date: 2026-02-28

Adds:
- Composite index on reviews(booster_id, is_public, created_at DESC) for the
  GET /customer/boosters/{booster_id}/reviews paginated query.
"""
from alembic import op


revision = "009_review_booster_index"
down_revision = "008_plain_description"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX ix_reviews_booster_public_created "
        "ON reviews (booster_id, is_public, created_at DESC)"
    )


def downgrade() -> None:
    op.drop_index("ix_reviews_booster_public_created", table_name="reviews")
