"""Add version column to orders and new audit action enum values

Revision ID: 018_order_edge_cases
Revises: 017_add_reassign_enums
Create Date: 2026-03-02

Adds:
- 'version' integer column to orders table (NOT NULL DEFAULT 1)
- 'order_flagged_stuck' value to auditaction enum
- 'order_partial_completion_reviewed' value to auditaction enum
- 'order_recovery_flagged' value to auditaction enum
"""

from alembic import op
import sqlalchemy as sa

revision = "018_order_edge_cases"
down_revision = "017_add_reassign_enums"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.execute("ALTER TYPE auditaction ADD VALUE 'order_flagged_stuck'")
    op.execute("ALTER TYPE auditaction ADD VALUE 'order_partial_completion_reviewed'")
    op.execute("ALTER TYPE auditaction ADD VALUE 'order_recovery_flagged'")


def downgrade() -> None:
    op.drop_column("orders", "version")
    # PostgreSQL does not support removing values from enum types.
    # The new auditaction values will remain but are unused.
