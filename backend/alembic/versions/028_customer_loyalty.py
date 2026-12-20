"""Add customer loyalty tier system.

Creates customerloyaltytier enum type, customer_loyalty_tier_configs table,
customer_tier_histories table, adds customer_loyalty_tier column to users,
and adds LOYALTY_TIER_PROMOTED to auditaction enum.

Revision ID: 028_customer_loyalty
Revises: 027_review_reminder_audit
Create Date: 2026-03-10
"""

import uuid
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID

revision = "028_customer_loyalty"
down_revision = "027_review_reminder_audit"
branch_labels = None
depends_on = None


def _table_exists(conn, table_name: str) -> bool:
    result = conn.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t)"
    ), {"t": table_name})
    return result.scalar()


def _column_exists(conn, table_name: str, column_name: str) -> bool:
    result = conn.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = :t AND column_name = :c)"
    ), {"t": table_name, "c": column_name})
    return result.scalar()


def _enum_value_exists(conn, enum_name: str, value: str) -> bool:
    result = conn.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM pg_enum e JOIN pg_type t ON e.enumtypid = t.oid WHERE t.typname = :e AND e.enumlabel = :v)"
    ), {"e": enum_name, "v": value})
    return result.scalar()

# Default tier configs to seed
DEFAULT_CONFIGS = [
    {"tier_level": "bronze", "display_name": "Bronze", "min_completed_orders": 0, "discount_percentage": 0, "color": "#CD7F32", "sort_order": 1},
    {"tier_level": "silver", "display_name": "Silver", "min_completed_orders": 5, "discount_percentage": 3, "color": "#C0C0C0", "sort_order": 2},
    {"tier_level": "gold", "display_name": "Gold", "min_completed_orders": 15, "discount_percentage": 5, "color": "#FFD700", "sort_order": 3},
    {"tier_level": "platinum", "display_name": "Platinum", "min_completed_orders": 30, "discount_percentage": 8, "color": "#E5E4E2", "sort_order": 4},
    {"tier_level": "diamond", "display_name": "Diamond", "min_completed_orders": 50, "discount_percentage": 12, "color": "#B9F2FF", "sort_order": 5},
]


def upgrade() -> None:
    conn = op.get_bind()

    # 1. Create customerloyaltytier enum type (idempotent for partial migration recovery)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE customerloyaltytier AS ENUM ('bronze', 'silver', 'gold', 'platinum', 'diamond');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """)

    # 2. Create customer_loyalty_tier_configs table (idempotent)
    if not _table_exists(conn, "customer_loyalty_tier_configs"):
        op.create_table(
            "customer_loyalty_tier_configs",
            sa.Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
            sa.Column("tier_level", postgresql.ENUM("bronze", "silver", "gold", "platinum", "diamond", name="customerloyaltytier", create_type=False), unique=True, nullable=False),
            sa.Column("display_name", sa.String(50), nullable=False),
            sa.Column("min_completed_orders", sa.Integer, nullable=False),
            sa.Column("discount_percentage", sa.Integer, nullable=False),
            sa.Column("color", sa.String(10), nullable=False),
            sa.Column("sort_order", sa.Integer, nullable=False),
            sa.Column("is_active", sa.Boolean, server_default="true"),
            sa.Column("created_at", sa.DateTime(timezone=False)),
            sa.Column("updated_at", sa.DateTime(timezone=False)),
        )

    # 3. Create customer_tier_histories table (idempotent)
    if not _table_exists(conn, "customer_tier_histories"):
        op.create_table(
            "customer_tier_histories",
            sa.Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
            sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("old_tier", postgresql.ENUM("bronze", "silver", "gold", "platinum", "diamond", name="customerloyaltytier", create_type=False), nullable=False),
            sa.Column("new_tier", postgresql.ENUM("bronze", "silver", "gold", "platinum", "diamond", name="customerloyaltytier", create_type=False), nullable=False),
            sa.Column("trigger", postgresql.ENUM("order_completion", "scheduled_evaluation", "admin_override", "system_migration", name="tierchangetrigger", create_type=False), nullable=False),
            sa.Column("triggered_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True, index=True),
            sa.Column("reason", sa.Text, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=False)),
        )

    # 4. Add customer_loyalty_tier column to users table (idempotent)
    if not _column_exists(conn, "users", "customer_loyalty_tier"):
        op.add_column(
            "users",
            sa.Column(
                "customer_loyalty_tier",
                postgresql.ENUM("bronze", "silver", "gold", "platinum", "diamond", name="customerloyaltytier", create_type=False),
                server_default="bronze",
                nullable=False,
            ),
        )

    # 5. Add LOYALTY_TIER_PROMOTED to auditaction enum (idempotent)
    if not _enum_value_exists(conn, "auditaction", "loyalty_tier_promoted"):
        op.execute("ALTER TYPE auditaction ADD VALUE 'loyalty_tier_promoted'")

    # 6. Seed default tier configs (idempotent — skip if already seeded)
    # Use raw SQL with inline values to avoid asyncpg type mismatch on enum column
    existing_count = conn.execute(sa.text("SELECT count(*) FROM customer_loyalty_tier_configs")).scalar()
    if existing_count == 0:
        for cfg in DEFAULT_CONFIGS:
            conn.execute(
                sa.text(
                    "INSERT INTO customer_loyalty_tier_configs "
                    "(id, tier_level, display_name, min_completed_orders, discount_percentage, color, sort_order, is_active, created_at, updated_at) "
                    "VALUES (:id, CAST(:tier_level AS customerloyaltytier), "
                    ":display_name, :min_completed_orders, :discount_percentage, "
                    ":color, :sort_order, true, now(), now())"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "tier_level": cfg["tier_level"],
                    "display_name": cfg["display_name"],
                    "min_completed_orders": cfg["min_completed_orders"],
                    "discount_percentage": cfg["discount_percentage"],
                    "color": cfg["color"],
                    "sort_order": cfg["sort_order"],
                },
            )


def downgrade() -> None:
    op.drop_column("users", "customer_loyalty_tier")
    op.drop_table("customer_tier_histories")
    op.drop_table("customer_loyalty_tier_configs")
    op.execute("DROP TYPE customerloyaltytier")
    # Note: Cannot remove enum value from auditaction in PostgreSQL
