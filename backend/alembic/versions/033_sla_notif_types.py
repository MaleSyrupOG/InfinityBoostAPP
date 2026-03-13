"""Add SLA_WARNING and SLA_BREACH to notificationtype enum.

Revision ID: 033_sla_notif_types
Revises: 032_sla_alert_enum
Create Date: 2026-03-13
"""

from alembic import op

# revision identifiers
revision = "033_sla_notif_types"
down_revision = "032_sla_alert_enum"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'sla_warning'")
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'sla_breach'")


def downgrade() -> None:
    # PostgreSQL cannot remove enum values; this is a no-op.
    pass
