"""The seats of the raid runs: what an item added to the price, who cannot come, who waits before they send their gold, and one live
seat for each customer in a run. And the date that the limit to cancel of a run was counted from.

Nobody could buy a seat before this. Going back, the seats stay, without what is written here of them.
"""
from alembic import op

revision = "078_raid_seats"
down_revision = "077_raid_boosters"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE raid_seats ADD COLUMN item_gold BIGINT NOT NULL DEFAULT 0, ADD COLUMN is_absent BOOLEAN NOT NULL DEFAULT false, "
    "ADD COLUMN told_to_wait BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE raid_runs ADD COLUMN agreed_start_at TIMESTAMP",
    "UPDATE raid_runs SET agreed_start_at = start_at",
    "ALTER TABLE raid_runs ALTER COLUMN agreed_start_at SET NOT NULL",
    "CREATE UNIQUE INDEX uq_orders_one_seat ON orders (raid_run_id, customer_id) WHERE raid_run_id IS NOT NULL AND status <> 'CANCELLED'",
)
DOWNGRADE = (
    "DROP INDEX uq_orders_one_seat",
    "ALTER TABLE raid_runs DROP COLUMN agreed_start_at",
    "ALTER TABLE raid_seats DROP COLUMN item_gold, DROP COLUMN is_absent, DROP COLUMN told_to_wait",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
