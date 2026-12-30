"""An advertiser can pay back the commission that they kept of an order that goes on: it is theirs again when it is completed.

Going back, what they paid back is of no order, as before.
"""
from alembic import op

revision = "075_commission_paid_back"
down_revision = "074_advertiser_collects"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """
        ALTER TABLE advertiser_payments ADD COLUMN paid_back_order_id UUID REFERENCES orders (id),
            ADD CONSTRAINT ck_advertiser_payments_paid_back CHECK (paid_back_order_id IS NULL OR amount < 0)
        """
    )


def downgrade():
    op.execute("ALTER TABLE advertiser_payments DROP COLUMN paid_back_order_id")
