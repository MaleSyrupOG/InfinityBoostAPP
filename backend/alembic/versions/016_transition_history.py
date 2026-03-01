"""Add order_transition_history table for state machine tracking

Revision ID: 016_transition_history
Revises: 015_payment_reject_reason
Create Date: 2026-03-01

Adds:
- actortype enum (customer, booster, admin, system)
- transitiontype enum (status, step)
- order_transition_history table for recording all state transitions
- OVERRIDE_STATUS value to existing auditaction enum
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op


revision = "016_transition_history"
down_revision = "015_payment_reject_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    actortype = postgresql.ENUM("customer", "booster", "admin", "system", name="actortype", create_type=False)
    transitiontype = postgresql.ENUM("status", "step", name="transitiontype", create_type=False)
    actortype.create(op.get_bind(), checkfirst=True)
    transitiontype.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "order_transition_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("transition_type", transitiontype, nullable=False),
        sa.Column("from_value", sa.String(50), nullable=True),
        sa.Column("to_value", sa.String(50), nullable=False),
        sa.Column("actor_type", actortype, nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("is_override", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False, index=True),
    )

    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'override_status'")


def downgrade() -> None:
    op.drop_table("order_transition_history")
    op.execute("DROP TYPE IF EXISTS transitiontype")
    op.execute("DROP TYPE IF EXISTS actortype")
