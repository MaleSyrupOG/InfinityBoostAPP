"""Add missing audit action enum values for assembly and payout features.

Revision ID: 024_payout_audit
Revises: 023_ad_comm_bp
Create Date: 2026-03-08

Adds to auditaction enum:
- 'partial_approve' (assembly)
- 'extend_timeout' (assembly)
- 'payout_initiated'
- 'payout_sent'
- 'payout_cancelled'
- 'payout_confirmed'
- 'payout_stale_alert'
- 'payout_amount_flagged'
"""

from alembic import op

revision = "024_payout_audit"
down_revision = "023_ad_comm_bp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Assembly audit actions (added in code during Phase 9, never migrated)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'partial_approve'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'extend_timeout'")

    # Payout audit actions (added in code during Epic 5, never migrated)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_initiated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_sent'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_cancelled'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_confirmed'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_stale_alert'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_amount_flagged'")


def downgrade() -> None:
    # PostgreSQL does not support removing values from enum types.
    # These values will remain but are unused after downgrade.
    pass
