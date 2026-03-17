"""Add dispute_resolved and booster_warning_issued to notificationtype enum.

Revision ID: 038_dispute_notif_types
Revises: 037_user_warning_count
Create Date: 2026-03-17
"""

from alembic import op

revision = "038_dispute_notif_types"
down_revision = "037_user_warning_count"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'dispute_resolved'")
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'booster_warning_issued'")


def downgrade() -> None:
    pass
