"""Add customer milestone tracking tables and enums.

Creates milestone config and achievement tables for tracking customer
order count milestones with configurable rewards.

Revision ID: 030_customer_milestones
Revises: 029_loyalty_discount
Create Date: 2026-03-11
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, ENUM as PG_ENUM
from uuid import uuid4
from datetime import datetime, timezone

# revision identifiers
revision = "030_customer_milestones"
down_revision = "029_loyalty_discount"
branch_labels = None
depends_on = None


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def upgrade() -> None:
    # 1. Create customermilestone enum type
    customermilestone_enum = sa.Enum(
        "first_order", "fifth_order", "tenth_order",
        "twenty_fifth_order", "fiftieth_order", "hundredth_order",
        name="customermilestone",
    )
    customermilestone_enum.create(op.get_bind(), checkfirst=True)

    # 2. Create customer_milestone_configs table
    milestone_col_type = PG_ENUM(
        "first_order", "fifth_order", "tenth_order",
        "twenty_fifth_order", "fiftieth_order", "hundredth_order",
        name="customermilestone", create_type=False,
    )
    op.create_table(
        "customer_milestone_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("milestone", milestone_col_type, unique=True, nullable=False),
        sa.Column("label", sa.String(50), nullable=False),
        sa.Column("order_threshold", sa.Integer(), nullable=False),
        sa.Column("reward_type", sa.String(20), nullable=False),
        sa.Column("reward_value", sa.Integer(), server_default="0"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon", sa.String(10), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true"),
        sa.Column("retroactive", sa.Boolean(), server_default="false"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_milestone_config_active",
        "customer_milestone_configs",
        ["milestone", "is_active"],
    )

    # 3. Create customer_milestone_achievements table
    op.create_table(
        "customer_milestone_achievements",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("milestone", milestone_col_type, nullable=False),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("reward_type", sa.String(20), nullable=True),
        sa.Column("reward_value", sa.Integer(), nullable=True),
        sa.Column("reward_applied", sa.Boolean(), server_default="false"),
        sa.Column("achieved_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "milestone", name="uq_user_milestone"),
    )

    # 4. Add MILESTONE_ACHIEVED to auditaction enum
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'milestone_achieved'")

    # 5. Add MILESTONE_ACHIEVED to notificationtype enum
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'milestone_achieved'")

    # 6. Seed default milestone configs via raw SQL (asyncpg requires explicit enum cast)
    now = _utc_now_naive()
    seeds = [
        ("first_order", "First Order!", 1, "recognition", 0, "Welcome to Infinity Boost!", "\U0001f389"),
        ("fifth_order", "Regular!", 5, "bonus_gold", 500, "You've completed 5 orders! 500 gold bonus credited to your account.", "\u2b50"),
        ("tenth_order", "Dedicated!", 10, "bonus_gold", 1000, "You've completed 10 orders! 1000 gold bonus credited to your account.", "\U0001f31f"),
        ("twenty_fifth_order", "Loyal!", 25, "bonus_gold", 2500, "You've completed 25 orders! 2500 gold bonus credited to your account.", "\U0001f48e"),
        ("fiftieth_order", "Champion!", 50, "bonus_gold", 5000, "You've completed 50 orders! 5000 gold bonus credited to your account.", "\U0001f3c6"),
        ("hundredth_order", "Legend!", 100, "bonus_gold", 10000, "You've completed 100 orders! 10000 gold bonus credited to your account.", "\U0001f451"),
    ]
    for milestone, label, threshold, reward_type, reward_value, description, icon in seeds:
        op.execute(
            sa.text(
                "INSERT INTO customer_milestone_configs "
                "(id, milestone, label, order_threshold, reward_type, reward_value, "
                "description, icon, is_active, retroactive, created_at, updated_at) "
                "VALUES (:id, CAST(:milestone AS customermilestone), :label, :threshold, "
                ":reward_type, :reward_value, :description, :icon, true, false, :now, :now)"
            ).bindparams(
                id=uuid4(), milestone=milestone, label=label, threshold=threshold,
                reward_type=reward_type, reward_value=reward_value,
                description=description, icon=icon, now=now,
            )
        )


def downgrade() -> None:
    op.drop_table("customer_milestone_achievements")
    op.drop_table("customer_milestone_configs")
    # Note: Cannot remove enum values from PostgreSQL enum types in downgrade.
    # The customermilestone enum type and added auditaction/notificationtype values
    # will remain. Drop the enum type if no tables reference it.
    sa.Enum(name="customermilestone").drop(op.get_bind(), checkfirst=True)
