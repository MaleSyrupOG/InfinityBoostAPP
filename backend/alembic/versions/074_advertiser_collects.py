"""An advertiser collects the gold of the orders that they book, and hands it over less their commission.

Nobody may do it, and no order is collected, until an admin says so. Going back is refused while an advertiser has the gold of a
customer: the version of before does not know it, and would cancel the order.
"""
from alembic import op

revision = "074_advertiser_collects"
down_revision = "073_admin_notices"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE gold_receivers ADD COLUMN advertiser_id UUID REFERENCES users (id) ON DELETE CASCADE",
    "CREATE INDEX ix_gold_receivers_advertiser_id ON gold_receivers (advertiser_id)",
    """
    ALTER TABLE orders ADD COLUMN advertiser_collects BOOLEAN NOT NULL DEFAULT false, ADD COLUMN stopped_collecting_at TIMESTAMP,
        ADD COLUMN collected_at TIMESTAMP, ADD COLUMN handed_over_at TIMESTAMP,
        ADD CONSTRAINT ck_orders_advertiser_collects
            CHECK (NOT advertiser_collects OR (advertiser_id IS NOT NULL AND advertiser_commission_rate_bp IS NOT NULL))
    """,
    """
    ALTER TABLE advertiser_payments ADD COLUMN kept_order_id UUID REFERENCES orders (id),
        ADD CONSTRAINT ck_advertiser_payments_kept CHECK (kept_order_id IS NULL OR amount > 0)
    """,
    "CREATE UNIQUE INDEX uq_advertiser_payments_kept ON advertiser_payments (kept_order_id) WHERE status = 'confirmed'",
)
DOWNGRADE = (
    """
    DO $$ BEGIN
        IF EXISTS (
            SELECT 1 FROM orders
            WHERE advertiser_collects AND payment_submitted_at IS NOT NULL AND status IN ('PENDING', 'CANCELLED')
        ) THEN
            RAISE EXCEPTION 'An advertiser has the gold of an order. Write it down or close it in Advertiser Pays first';
        END IF;
    END $$
    """,
    # Nobody has paid them. Without a character they get one of the platform, and the whole time to pay
    "UPDATE orders SET pay_to_character = NULL, pay_to_realm = NULL WHERE advertiser_collects AND status = 'PENDING' AND gold_paid = 0",
    "DELETE FROM gold_receivers WHERE advertiser_id IS NOT NULL",
    "ALTER TABLE advertiser_payments DROP COLUMN kept_order_id",
    """
    ALTER TABLE orders DROP COLUMN advertiser_collects, DROP COLUMN stopped_collecting_at, DROP COLUMN collected_at,
        DROP COLUMN handed_over_at
    """,
    "ALTER TABLE gold_receivers DROP COLUMN advertiser_id",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
