"""The boosters of the raid runs: what they write when they sign up, the channel of each run, the notices with an hour that were told,
and what Discord has not said yet: the private messages, and the notices for the channel of the admins.

A run that was cancelled before this has no channel. One that nobody started is told when this arrives: its hour came, and it is true.
Going back, the sign-ups stay without their notes, and the bot forgets the channels: somebody has to delete them.
"""
from alembic import op

revision = "077_raid_boosters"
down_revision = "076_mail_of_a_payment"
branch_labels = None
depends_on = None

UPGRADE = (
    "ALTER TABLE raid_signups ADD COLUMN killed_bosses BOOLEAN NOT NULL DEFAULT false, ADD COLUMN note VARCHAR(300) NOT NULL DEFAULT ''",
    "ALTER TABLE raid_runs ADD COLUMN channel_id VARCHAR(50), ADD COLUMN pinned_id VARCHAR(50), ADD COLUMN ended_at TIMESTAMP, "
    "ADD COLUMN told JSONB NOT NULL DEFAULT '[]'",
    "UPDATE raid_runs SET ended_at = updated_at WHERE status IN ('completed', 'cancelled')",
    "ALTER TABLE notifications ADD COLUMN discord_until TIMESTAMP, ADD COLUMN look VARCHAR(30)",
    "CREATE INDEX ix_notifications_discord_until ON notifications (discord_until) WHERE discord_until IS NOT NULL",
    "CREATE TABLE admin_notices (id UUID PRIMARY KEY, title VARCHAR(200) NOT NULL, message TEXT NOT NULL, url VARCHAR(200) NOT NULL, "
    "call_admins BOOLEAN NOT NULL, discord_until TIMESTAMP, created_at TIMESTAMP NOT NULL)",
)
DOWNGRADE = (
    "DROP TABLE admin_notices",
    "ALTER TABLE notifications DROP COLUMN discord_until, DROP COLUMN look",
    "ALTER TABLE raid_runs DROP COLUMN channel_id, DROP COLUMN pinned_id, DROP COLUMN ended_at, DROP COLUMN told",
    "ALTER TABLE raid_signups DROP COLUMN killed_bosses, DROP COLUMN note",
)


def upgrade():
    for statement in UPGRADE:
        op.execute(statement)


def downgrade():
    for statement in DOWNGRADE:
        op.execute(statement)
