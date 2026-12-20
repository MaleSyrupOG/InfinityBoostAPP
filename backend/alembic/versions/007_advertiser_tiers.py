"""Add advertiser tier system columns

Revision ID: 007_advertiser_tiers
Revises: 006_bundles_game_id
Create Date: 2026-02-27

Adds:
- advertisertier enum type
- advertiser_tier column on users table (default 'bronze')
- total_advertised_gold column on users table (default 0)
- commission_rate_at_completion column on orders table (nullable float)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "007_advertiser_tiers"
down_revision: Union[str, None] = "006_bundles_game_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create the enum type first
    advertisertier = sa.Enum(
        "bronze", "silver", "gold", "platinum", "diamond",
        name="advertisertier",
    )
    advertisertier.create(op.get_bind(), checkfirst=True)

    # Add advertiser tier columns to users
    op.add_column("users", sa.Column(
        "advertiser_tier",
        advertisertier,
        server_default="bronze",
        nullable=False,
    ))
    op.add_column("users", sa.Column(
        "total_advertised_gold",
        sa.BigInteger(),
        server_default="0",
        nullable=False,
    ))

    # Add commission rate snapshot to orders
    op.add_column("orders", sa.Column(
        "commission_rate_at_completion",
        sa.Float(),
        nullable=True,
    ))

    # Backfill: calculate total_advertised_gold from completed orders
    op.execute("""
        UPDATE users SET total_advertised_gold = COALESCE(
            (SELECT SUM(o.total_gold)
             FROM orders o
             WHERE o.advertiser_id = users.id
               AND upper(o.status::text) = 'COMPLETED'),
            0
        )
        WHERE role = 'advertiser';
    """)

    # Backfill: assign tiers based on total_advertised_gold
    op.execute("""
        UPDATE users SET advertiser_tier = CASE
            WHEN total_advertised_gold >= 15000000 THEN 'diamond'::advertisertier
            WHEN total_advertised_gold >= 5000000  THEN 'platinum'::advertisertier
            WHEN total_advertised_gold >= 2000000  THEN 'gold'::advertisertier
            WHEN total_advertised_gold >= 500000   THEN 'silver'::advertisertier
            ELSE 'bronze'::advertisertier
        END
        WHERE role = 'advertiser';
    """)

    # Backfill: set commission_rate_at_completion for existing completed orders
    # Use the advertiser's current rate (post-backfill) as best approximation
    op.execute("""
        UPDATE orders SET commission_rate_at_completion = (
            SELECT CASE u.advertiser_tier
                WHEN 'diamond'::advertisertier  THEN 0.35
                WHEN 'platinum'::advertisertier THEN 0.33
                WHEN 'gold'::advertisertier     THEN 0.30
                WHEN 'silver'::advertisertier   THEN 0.27
                ELSE 0.25
            END
            FROM users u WHERE u.id = orders.advertiser_id
        )
        WHERE upper(status::text) = 'COMPLETED' AND advertiser_id IS NOT NULL;
    """)


def downgrade() -> None:
    op.drop_column("orders", "commission_rate_at_completion")
    op.drop_column("users", "total_advertised_gold")
    op.drop_column("users", "advertiser_tier")
    sa.Enum(name="advertisertier").drop(op.get_bind(), checkfirst=True)
