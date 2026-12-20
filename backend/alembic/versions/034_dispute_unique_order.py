"""Add partial unique index preventing duplicate open disputes per order.

Revision ID: 034_dispute_unique_order
Revises: 033_sla_notif_types
Create Date: 2026-03-17
"""

from alembic import op

revision = "034_dispute_unique_order"
down_revision = "033_sla_notif_types"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF 'closed' = ANY(enum_range(NULL::disputestatus)::text[]) THEN
                CREATE UNIQUE INDEX IF NOT EXISTS uq_dispute_order_open
                ON disputes (order_id) WHERE status NOT IN ('closed', 'resolved');
            ELSE
                CREATE UNIQUE INDEX IF NOT EXISTS uq_dispute_order_open
                ON disputes (order_id) WHERE status NOT IN ('CLOSED', 'RESOLVED');
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_dispute_order_open")
