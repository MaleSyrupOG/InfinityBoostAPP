"""Add wrong_service to disputecategory enum.

Revision ID: 035_wrong_service_cat
Revises: 034_dispute_unique_order
Create Date: 2026-03-17
"""

from alembic import op

revision = "035_wrong_service_cat"
down_revision = "034_dispute_unique_order"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE disputecategory ADD VALUE IF NOT EXISTS 'wrong_service'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # The value remains but is unused after downgrade.
    pass
