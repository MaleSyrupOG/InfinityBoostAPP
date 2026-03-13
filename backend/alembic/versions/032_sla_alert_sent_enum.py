"""Add SLA_ALERT_SENT to audit_action enum.

Revision ID: 032_sla_alert_enum
Revises: 031_affiliate_bigint
Create Date: 2026-03-13
"""

from alembic import op

# revision identifiers
revision = "032_sla_alert_enum"
down_revision = "031_affiliate_bigint"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'sla_alert_sent'")


def downgrade() -> None:
    # PostgreSQL cannot remove enum values; this is a no-op.
    pass
