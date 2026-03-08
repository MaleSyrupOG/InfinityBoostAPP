"""Add missing audit action enum values for assembly and payout features.

Revision ID: 024_payout_audit
Revises: 023_ad_comm_bp
Create Date: 2026-03-08

SQLAlchemy Enum(PythonEnum) uses the enum .name (UPPERCASE) by default,
not the .value (lowercase). The baseline migration created UPPERCASE values,
but migrations 010-018 incorrectly added lowercase .value strings.
This migration adds both forms for all values added since migration 010,
ensuring compatibility regardless of which form SQLAlchemy sends.
"""

from alembic import op

revision = "024_payout_audit"
down_revision = "023_ad_comm_bp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # All values added by migrations 010-018 were lowercase (.value).
    # SQLAlchemy sends UPPERCASE (.name). Add UPPERCASE variants.
    # Using IF NOT EXISTS so this is safe to re-run.

    # From migration 010 (service audit actions)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'service_disabled'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'SERVICE_DISABLED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'service_enabled'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'SERVICE_ENABLED'")

    # From migration 011 (bundle audit actions)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'bundle_updated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'BUNDLE_UPDATED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'bundle_deleted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'BUNDLE_DELETED'")

    # From migration 012 (flash sale audit actions)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'flash_sale_updated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'FLASH_SALE_UPDATED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'flash_sale_deleted'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'FLASH_SALE_DELETED'")

    # From migration 016 (override status)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'override_status'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'OVERRIDE_STATUS'")

    # From migration 017 (reassignment)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'order_reassigned'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'ORDER_REASSIGNED'")

    # From migration 018 (edge cases)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'order_flagged_stuck'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'ORDER_FLAGGED_STUCK'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'order_partial_completion_reviewed'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'ORDER_PARTIAL_COMPLETION_REVIEWED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'order_recovery_flagged'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'ORDER_RECOVERY_FLAGGED'")

    # Assembly audit actions (Phase 9, never migrated)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'partial_approve'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PARTIAL_APPROVE'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'extend_timeout'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'EXTEND_TIMEOUT'")

    # Payout audit actions (Epic 5, never migrated)
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_initiated'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_INITIATED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_sent'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_SENT'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_cancelled'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_CANCELLED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_confirmed'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_CONFIRMED'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_stale_alert'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_STALE_ALERT'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'payout_amount_flagged'")
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'PAYOUT_AMOUNT_FLAGGED'")


def downgrade() -> None:
    # PostgreSQL does not support removing values from enum types.
    # These values will remain but are unused after downgrade.
    pass
