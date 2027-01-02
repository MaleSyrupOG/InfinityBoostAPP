"""What a dispute gives back and what an affiliate earns can be as much as an order, which has 64 bits.

Going back, an amount that does not fit any more stops it, and nothing changes: it is not cut.
"""
from alembic import op

revision = "088_gold_of_64_bits"
down_revision = "087_one_application_form"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE disputes ALTER COLUMN refund_amount TYPE BIGINT, ALTER COLUMN refund_balance TYPE BIGINT",
    "ALTER TABLE affiliate_earnings ALTER COLUMN order_gold TYPE BIGINT, ALTER COLUMN commission_gold TYPE BIGINT",
    "ALTER TABLE affiliate_payouts ALTER COLUMN amount TYPE BIGINT",
)
DOWNGRADE = (
    "ALTER TABLE disputes ALTER COLUMN refund_amount TYPE INTEGER, ALTER COLUMN refund_balance TYPE INTEGER",
    "ALTER TABLE affiliate_earnings ALTER COLUMN order_gold TYPE INTEGER, ALTER COLUMN commission_gold TYPE INTEGER",
    "ALTER TABLE affiliate_payouts ALTER COLUMN amount TYPE INTEGER",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
