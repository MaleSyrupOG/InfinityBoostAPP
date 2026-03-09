"""Add REVIEW_REMINDER_SENT to auditaction enum.

Revision ID: 027_review_reminder_audit
Revises: 026_review_updated_at
Create Date: 2026-03-09
"""

from alembic import op

revision = "027_review_reminder_audit"
down_revision = "026_review_updated_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE auditaction ADD VALUE 'review_reminder_sent'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values directly.
    # In practice, the stale value is harmless; a full type replacement
    # would be needed for a true rollback.
    pass
