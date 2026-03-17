"""Convert audit_logs.action from enum to varchar(100).

Eliminates mixed-case enum issues between UPPERCASE (production legacy)
and lowercase (recent migrations) audit action values.

Revision ID: 039_audit_action_varchar
Revises: 038_dispute_notif_types
Create Date: 2026-03-17
"""

from alembic import op
import sqlalchemy as sa

revision = "039_audit_action_varchar"
down_revision = "038_dispute_notif_types"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Convert enum column to varchar — preserves existing values as-is
    op.execute(
        "ALTER TABLE audit_logs "
        "ALTER COLUMN action TYPE VARCHAR(100) USING action::text"
    )


def downgrade() -> None:
    # Best-effort: convert back to enum (may fail if unknown values exist)
    op.execute(
        "ALTER TABLE audit_logs "
        "ALTER COLUMN action TYPE auditaction USING action::auditaction"
    )
