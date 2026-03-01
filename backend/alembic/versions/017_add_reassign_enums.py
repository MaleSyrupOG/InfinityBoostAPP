"""Add reassignment enum values to orderboosterstatus and auditaction

Revision ID: 017_add_reassign_enums
Revises: 016_transition_history
Create Date: 2026-03-01

Adds:
- 'reassigned' value to orderboosterstatus enum
- 'order_reassigned' value to auditaction enum
"""

from alembic import op

revision = "017_add_reassign_enums"
down_revision = "016_transition_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE orderboosterstatus ADD VALUE 'reassigned'")
    op.execute("ALTER TYPE auditaction ADD VALUE 'order_reassigned'")


def downgrade() -> None:
    # PostgreSQL does not support removing values from enum types.
    # The 'reassigned' and 'order_reassigned' values will remain but are unused.
    pass
