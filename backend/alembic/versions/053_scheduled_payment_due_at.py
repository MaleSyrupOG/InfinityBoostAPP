"""Let the orders for a later date be paid until that time, at most 60 days from now.

They had the same 24 hours as the rest: an order for next week was cancelled the day
after it was made. New orders already get the right date when they are saved. Any date
was accepted before, and an order for 2090 must not stay open until then.
"""
from alembic import op

revision = "053_scheduled_payment_due_at"
down_revision = "052_order_payment_due_at"
branch_labels = None
depends_on = None

# Same rule as services/payment_deadline.py: the later of the two dates, up to the limit.
# No deadline stays as it is.
USE_SCHEDULED_TIME = """
    UPDATE orders
    SET payment_due_at = LEAST(scheduled_for, (now() AT TIME ZONE 'UTC') + interval '60 days')
    WHERE status = 'PENDING'
      AND scheduled_for > payment_due_at
"""


def upgrade():
    op.execute(USE_SCHEDULED_TIME)


def downgrade():
    # Nothing sensible to restore: the shorter deadline was not kept, and it could be gone already.
    pass
