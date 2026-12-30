"""The night of a raid run: when it started, how it went, what goes back of each seat, and who does not agree with it.

No run could start before this. Going back, a run stays as it is, without what is written here of it.
"""
from alembic import op

revision = "079_raid_night"
down_revision = "078_raid_seats"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE raid_runs ADD COLUMN started_at TIMESTAMP, ADD COLUMN bosses_killed INTEGER, ADD COLUMN bosses_total INTEGER, "
    "ADD COLUMN report_note VARCHAR(500) NOT NULL DEFAULT '', ADD COLUMN report_version INTEGER NOT NULL DEFAULT 0, "
    "ADD CONSTRAINT ck_raid_runs_bosses CHECK (bosses_killed BETWEEN 0 AND bosses_total)",
    "ALTER TABLE raid_seats ADD COLUMN item_result VARCHAR(12), ADD COLUMN to_return BIGINT, ADD COLUMN returned BIGINT NOT NULL DEFAULT 0, "
    "ADD COLUMN return_why TEXT NOT NULL DEFAULT '', ADD COLUMN objection VARCHAR(500), ADD COLUMN objected_to INTEGER NOT NULL DEFAULT 0, "
    "ADD CONSTRAINT ck_raid_seats_item_result CHECK (item_result IN ('given', 'not_given', 'their_fault'))",
    "ALTER TABLE raid_signups ADD COLUMN objection VARCHAR(500), ADD COLUMN objected_to INTEGER NOT NULL DEFAULT 0",
)
DOWNGRADE = (
    "ALTER TABLE raid_signups DROP COLUMN objection, DROP COLUMN objected_to",
    "ALTER TABLE raid_seats DROP COLUMN item_result, DROP COLUMN to_return, DROP COLUMN returned, DROP COLUMN return_why, "
    "DROP COLUMN objection, DROP COLUMN objected_to",
    "ALTER TABLE raid_runs DROP COLUMN started_at, DROP COLUMN bosses_killed, DROP COLUMN bosses_total, DROP COLUMN report_note, "
    "DROP COLUMN report_version",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
