"""multi-booster schema -- OrderBooster junction table, assembly columns, role profiles

Revision ID: 002_multi_booster
Revises: 001_baseline
Create Date: 2026-02-05

Adds:
- 3 new PostgreSQL enum types: boosterrole, orderboosterstatus, assemblystatus
- order_boosters junction table with role, status, payout tracking
- assembly columns on orders (assembly_status, required_boosters, etc.)
- booster config columns on services (default_boosters_required, role_template)
- wow_roles column on users (booster WoW role profile)
- Backfills existing booster assignments into order_boosters with role=lead
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "002_multi_booster"
down_revision: Union[str, None] = "001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Create new enum types BEFORE any column references them
    # ------------------------------------------------------------------
    boosterrole_enum = postgresql.ENUM(
        "lead", "tank", "healer", "mdps", "rdps",
        name="boosterrole", create_type=False,
    )
    boosterrole_enum.create(op.get_bind(), checkfirst=True)

    orderboosterstatus_enum = postgresql.ENUM(
        "invited", "accepted", "active", "completed", "declined",
        name="orderboosterstatus", create_type=False,
    )
    orderboosterstatus_enum.create(op.get_bind(), checkfirst=True)

    assemblystatus_enum = postgresql.ENUM(
        "assembling", "ready", "in_progress", "completed",
        name="assemblystatus", create_type=False,
    )
    assemblystatus_enum.create(op.get_bind(), checkfirst=True)

    # ------------------------------------------------------------------
    # 2. Create order_boosters junction table
    # ------------------------------------------------------------------
    op.create_table(
        "order_boosters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booster_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", boosterrole_enum, nullable=False),
        sa.Column("status", orderboosterstatus_enum, nullable=False),
        sa.Column("payout_amount", sa.BigInteger(), nullable=True),
        sa.Column("invited_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("order_id", "booster_id", name="uq_order_booster"),
    )
    op.create_index("ix_order_boosters_order_id", "order_boosters", ["order_id"])
    op.create_index("ix_order_boosters_booster_id", "order_boosters", ["booster_id"])

    # ------------------------------------------------------------------
    # 3. Add multi-booster columns to orders
    # ------------------------------------------------------------------
    op.add_column("orders", sa.Column(
        "assembly_status", assemblystatus_enum, nullable=True
    ))
    op.add_column("orders", sa.Column(
        "assembly_timeout_at", sa.DateTime(), nullable=True
    ))
    op.add_column("orders", sa.Column(
        "required_boosters", sa.Integer(), nullable=False, server_default="1"
    ))
    op.add_column("orders", sa.Column(
        "role_template_override", postgresql.JSONB(), nullable=True
    ))
    op.create_index("ix_orders_assembly_status", "orders", ["assembly_status"])

    # ------------------------------------------------------------------
    # 4. Add multi-booster columns to services
    # ------------------------------------------------------------------
    op.add_column("services", sa.Column(
        "default_boosters_required", sa.Integer(), nullable=False, server_default="1"
    ))
    op.add_column("services", sa.Column(
        "role_template", postgresql.JSONB(), nullable=True
    ))

    # ------------------------------------------------------------------
    # 5. Add WoW roles column to users (booster profile)
    # ------------------------------------------------------------------
    op.add_column("users", sa.Column(
        "wow_roles", postgresql.JSONB(), nullable=True
    ))

    # ------------------------------------------------------------------
    # 6. Backfill existing booster assignments into order_boosters
    # ------------------------------------------------------------------
    op.execute("""
        INSERT INTO order_boosters (id, order_id, booster_id, role, status, invited_at, accepted_at, completed_at)
        SELECT
            gen_random_uuid(),
            o.id,
            o.booster_id,
            'lead',
            CASE
                WHEN o.status = 'completed' THEN 'completed'
                WHEN o.status IN ('in_progress', 'rolling') THEN 'active'
                ELSE 'accepted'
            END::orderboosterstatus,
            o.created_at,
            o.created_at,
            o.completed_at
        FROM orders o
        WHERE o.booster_id IS NOT NULL
    """)


def downgrade() -> None:
    # Drop columns in reverse order of addition
    op.drop_column("users", "wow_roles")

    op.drop_column("services", "role_template")
    op.drop_column("services", "default_boosters_required")

    op.drop_index("ix_orders_assembly_status", table_name="orders")
    op.drop_column("orders", "role_template_override")
    op.drop_column("orders", "required_boosters")
    op.drop_column("orders", "assembly_timeout_at")
    op.drop_column("orders", "assembly_status")

    # Drop junction table and indexes
    op.drop_index("ix_order_boosters_booster_id", table_name="order_boosters")
    op.drop_index("ix_order_boosters_order_id", table_name="order_boosters")
    op.drop_table("order_boosters")

    # Drop enum types
    sa.Enum(name="assemblystatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="orderboosterstatus").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="boosterrole").drop(op.get_bind(), checkfirst=True)
