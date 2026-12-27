"""Store when the web said that the time to build a team ran out, and free the teams that were left stuck.

What Discord had said already is not said again. A started order that an admin sent back to Confirmed kept a team
that could not start: it is complete, so its leader can start it. The team of a cancelled order was never closed.
"""
from alembic import op

revision = "059_team_recovery"
down_revision = "058_team_invitations"
branch_labels = None
depends_on = None

ADD_COLUMN = """
    ALTER TABLE orders ADD COLUMN timeout_told_at TIMESTAMP
"""
TOLD_BEFORE = """
    UPDATE orders SET timeout_told_at = timeout_notified_at
"""
# The places first: they are found by the state of their order. The shares are locked again when it starts.
FREE_THE_STUCK = """
    UPDATE order_boosters
    SET payout_amount = NULL,
        status = CASE WHEN order_boosters.status = 'ACTIVE' AND role <> 'LEAD' THEN 'ACCEPTED' ELSE order_boosters.status END
    FROM orders
    WHERE orders.id = order_boosters.order_id
        AND orders.status = 'CONFIRMED' AND orders.assembly_status = 'IN_PROGRESS';
    UPDATE orders SET assembly_status = 'READY' WHERE status = 'CONFIRMED' AND assembly_status = 'IN_PROGRESS'
"""
CLOSE_THE_CANCELLED = """
    UPDATE order_boosters SET status = 'REASSIGNED'
    FROM orders
    WHERE orders.id = order_boosters.order_id
        AND orders.status = 'CANCELLED' AND orders.required_boosters > 1 AND order_boosters.status = 'INVITED';
    UPDATE orders SET assembly_status = NULL, assembly_timeout_at = NULL
    WHERE status = 'CANCELLED' AND required_boosters > 1
"""


def upgrade():
    op.execute(ADD_COLUMN)
    op.execute(TOLD_BEFORE)
    for change in (FREE_THE_STUCK, CLOSE_THE_CANCELLED):
        for statement in change.split(";"):
            op.execute(statement)


def downgrade():
    op.execute("ALTER TABLE orders DROP COLUMN timeout_told_at")
