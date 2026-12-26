"""Fill users.total_completed, which no code path ever wrote.

The application now recounts it whenever an order becomes COMPLETED
(app/services/booster_stats.py). This applies the same count once to existing
rows so Performance, public profiles, badges and recommendations stop showing
zero for boosters with completed orders.
"""
from alembic import op

revision = "051_backfill_total_completed"
down_revision = "050_order_refund"
branch_labels = None
depends_on = None

# Same rule as booster_stats.CREDITED_SEATS: a completed order counts for the
# order's booster and for every seat that was accepted, active or completed.
BACKFILL = """
    UPDATE users AS u
    SET total_completed = (
        SELECT count(*)
        FROM orders AS o
        WHERE o.status = 'COMPLETED'
          AND (
            o.booster_id = u.id
            OR EXISTS (
                SELECT 1
                FROM order_boosters AS ob
                WHERE ob.order_id = o.id
                  AND ob.booster_id = u.id
                  AND ob.status IN ('ACCEPTED', 'ACTIVE', 'COMPLETED')
            )
          )
    )
"""


def upgrade():
    op.execute(BACKFILL)


def downgrade():
    # Nothing to restore: before this migration the column was 0 for everyone,
    # and putting zeros back would only make the data wrong again.
    pass
