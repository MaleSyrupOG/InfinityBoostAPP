"""Add customer milestone tracking tables and enums.

Creates milestone config and achievement tables for tracking customer
order count milestones with configurable rewards.

Revision ID: 030_customer_milestones
Revises: 029_loyalty_discount
Create Date: 2026-03-11
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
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
    op.create_table(
        "customer_milestone_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("milestone", sa.Enum(
            "first_order", "fifth_order", "tenth_order",
            "twenty_fifth_order", "fiftieth_order", "hundredth_order",
            name="customermilestone", create_type=False,
        ), unique=True, nullable=False),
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
        sa.Column("milestone", sa.Enum(
            "first_order", "fifth_order", "tenth_order",
            "twenty_fifth_order", "fiftieth_order", "hundredth_order",
            name="customermilestone", create_type=False,
        ), nullable=False),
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

    # 6. Seed default milestone configs
    now = _utc_now_naive()
    milestone_configs = sa.table(
        "customer_milestone_configs",
        sa.column("id", UUID(as_uuid=True)),
        sa.column("milestone", sa.String),
        sa.column("label", sa.String),
        sa.column("order_threshold", sa.Integer),
        sa.column("reward_type", sa.String),
        sa.column("reward_value", sa.Integer),
        sa.column("description", sa.Text),
        sa.column("icon", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("retroactive", sa.Boolean),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    op.bulk_insert(milestone_configs, [
        {
            "id": uuid4(), "milestone": "first_order", "label": "First Order!",
            "order_threshold": 1, "reward_type": "recognition", "reward_value": 0,
            "description": "Welcome to Infinity Boost!", "icon": "\U0001f389",
            "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
        {
            "id": uuid4(), "milestone": "fifth_order", "label": "Regular!",
            "order_threshold": 5, "reward_type": "bonus_gold", "reward_value": 500,
            "description": "You've completed 5 orders! 500 gold bonus credited to your account.",
            "icon": "\u2b50", "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
        {
            "id": uuid4(), "milestone": "tenth_order", "label": "Dedicated!",
            "order_threshold": 10, "reward_type": "bonus_gold", "reward_value": 1000,
            "description": "You've completed 10 orders! 1000 gold bonus credited to your account.",
            "icon": "\U0001f31f", "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
        {
            "id": uuid4(), "milestone": "twenty_fifth_order", "label": "Loyal!",
            "order_threshold": 25, "reward_type": "bonus_gold", "reward_value": 2500,
            "description": "You've completed 25 orders! 2500 gold bonus credited to your account.",
            "icon": "\U0001f48e", "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
        {
            "id": uuid4(), "milestone": "fiftieth_order", "label": "Champion!",
            "order_threshold": 50, "reward_type": "bonus_gold", "reward_value": 5000,
            "description": "You've completed 50 orders! 5000 gold bonus credited to your account.",
            "icon": "\U0001f3c6", "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
        {
            "id": uuid4(), "milestone": "hundredth_order", "label": "Legend!",
            "order_threshold": 100, "reward_type": "bonus_gold", "reward_value": 10000,
            "description": "You've completed 100 orders! 10000 gold bonus credited to your account.",
            "icon": "\U0001f451", "is_active": True, "retroactive": False,
            "created_at": now, "updated_at": now,
        },
    ])


def downgrade() -> None:
    op.drop_table("customer_milestone_achievements")
    op.drop_table("customer_milestone_configs")
    # Note: Cannot remove enum values from PostgreSQL enum types in downgrade.
    # The customermilestone enum type and added auditaction/notificationtype values
    # will remain. Drop the enum type if no tables reference it.
    sa.Enum(name="customermilestone").drop(op.get_bind(), checkfirst=True)
