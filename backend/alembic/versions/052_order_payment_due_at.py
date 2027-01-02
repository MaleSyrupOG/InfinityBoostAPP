"""Store when an unpaid order is cancelled (orders.payment_due_at).

The deadline used to live in the Discord bot and counted from the creation. The orders
that wait for a payment now get a full day from the installation: nobody loses one at
that moment.
"""
from alembic import op
import sqlalchemy as sa

revision = "052_order_payment_due_at"
down_revision = "051_backfill_total_completed"
branch_labels = None
depends_on = None

# Same rule as services/payment_deadline.py: priced, nothing paid and not marked as sent.
GIVE_DEADLINE = """
    UPDATE orders
    SET payment_due_at = (now() AT TIME ZONE 'UTC') + interval '24 hours'
    WHERE status = 'PENDING'
      AND total_gold > 0
      AND coalesce(gold_paid, 0) = 0
      AND payment_submitted_at IS NULL
"""


def upgrade():
    op.add_column("orders", sa.Column("payment_due_at", sa.DateTime(), nullable=True))
    op.execute(GIVE_DEADLINE)


def downgrade():
    op.drop_column("orders", "payment_due_at")
