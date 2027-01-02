"""What an advertiser earns: 15% in Bronze, 20% in Silver, 25% in Gold, 30% in Platinum and 32% in Diamond.

The table is now the only place that says it, so Diamond gets its row. As before, no orders lead to it: an admin gives it.
A rate that the owner had changed stays as it is, and so does the one of every order that exists: the ones that had none
of their own save the one that they showed.
"""
from alembic import op

revision = "062_advertiser_rates"
down_revision = "061_screenshots_in_discord"
branch_labels = None
depends_on = None

UPGRADE = (
    """
    UPDATE orders SET advertiser_commission_rate_bp = COALESCE(
        CAST(round(orders.commission_rate_at_completion * 10000) AS BIGINT),
        CASE users.advertiser_tier
            WHEN 'bronze' THEN 2500 WHEN 'silver' THEN 3000 WHEN 'gold' THEN 3500 WHEN 'platinum' THEN 3800 ELSE 4000
        END)
    FROM users WHERE users.id = orders.advertiser_id AND orders.advertiser_commission_rate_bp IS NULL
    """,
    """
    UPDATE tier_configs SET commission_rate_bp = new.rate, updated_at = timezone('utc', now())
    FROM (VALUES ('bronze', 2500, 1500), ('silver', 3000, 2000), ('gold', 3500, 2500), ('platinum', 3800, 3000))
        AS new (tier, old, rate)
    WHERE tier_configs.tier_level::text = new.tier AND tier_configs.commission_rate_bp = new.old
    """,
    "ALTER TABLE tier_configs ALTER COLUMN min_orders_30d DROP NOT NULL",
    """
    INSERT INTO tier_configs
        (id, tier_level, display_name, min_orders_30d, min_completion_rate, commission_rate_bp, color, sort_order, is_active,
         created_at, updated_at)
    VALUES (gen_random_uuid(), 'diamond', 'Diamond', NULL, 0.90, 3200, '#B9F2FF', 5, true, timezone('utc', now()), timezone('utc', now()))
    ON CONFLICT (tier_level) DO NOTHING
    """,
)
# The orders keep what they saved.
DOWNGRADE = (
    "DELETE FROM tier_configs WHERE tier_level = 'diamond' AND commission_rate_bp = 3200 AND min_orders_30d IS NULL",
    """
    UPDATE tier_configs SET commission_rate_bp = old.rate, updated_at = timezone('utc', now())
    FROM (VALUES ('bronze', 1500, 2500), ('silver', 2000, 3000), ('gold', 2500, 3500), ('platinum', 3000, 3800))
        AS old (tier, new, rate)
    WHERE tier_configs.tier_level::text = old.tier AND tier_configs.commission_rate_bp = old.new
    """,
    # The version of before has no tier that only an admin gives: this is a number of orders that nobody reaches.
    "UPDATE tier_configs SET min_orders_30d = 999999999 WHERE min_orders_30d IS NULL",
    "ALTER TABLE tier_configs ALTER COLUMN min_orders_30d SET NOT NULL",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
